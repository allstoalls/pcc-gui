// Principal-box presentation of translated DOM/CSS data; no source JS executes.
#include "pcc_gui_document.h"
#import <CoreFoundation/CFStringTokenizer.h>
#import <objc/runtime.h>
static NSString *pcc_doc_trim(NSString *s) {
  return
      [s stringByTrimmingCharactersInSet:NSCharacterSet
                                             .whitespaceAndNewlineCharacterSet];
}
static NSArray<NSString *> *pcc_doc_words(NSString *s) {
  NSMutableArray *out = [NSMutableArray array];
  NSInteger depth = 0;
  unichar quote = 0;
  NSUInteger start = 0;
  for (NSUInteger i = 0; i <= s.length; i++) {
    unichar c = i < s.length ? [s characterAtIndex:i] : ' ';
    if (quote) {
      if (c == quote)
        quote = 0;
    } else if (c == '\'' || c == '"')
      quote = c;
    else if (c == '(')
      depth++;
    else if (c == ')')
      depth--;
    if (!quote && depth == 0 &&
        [[NSCharacterSet whitespaceAndNewlineCharacterSet]
            characterIsMember:c]) {
      if (i > start)
        [out addObject:[s substringWithRange:NSMakeRange(start, i - start)]];
      start = i + 1;
    }
  }
  return out;
}
static NSString *pcc_doc_resolve(NSString *s, NSDictionary *vars, int depth) {
  if (depth > 32)
    return @"";
  NSRange at = [s rangeOfString:@"var("];
  if (at.location == NSNotFound)
    return s;
  NSUInteger start = at.location + 4, end = start;
  NSInteger level = 1;
  while (end < s.length && level) {
    unichar c = [s characterAtIndex:end];
    if (c == '(')
      level++;
    if (c == ')')
      level--;
    if (level)
      end++;
  }
  if (level)
    return s;
  NSString *body = [s substringWithRange:NSMakeRange(start, end - start)];
  NSRange comma = [body rangeOfString:@","];
  NSString *name = pcc_doc_trim(comma.location == NSNotFound
                                    ? body
                                    : [body substringToIndex:comma.location]);
  NSString *value = vars[name];
  if (!value)
    value = comma.location == NSNotFound
                ? @""
                : [body substringFromIndex:comma.location + 1];
  value = pcc_doc_resolve(value, vars, depth + 1);
  return pcc_doc_resolve(
      [s stringByReplacingCharactersInRange:NSMakeRange(at.location,
                                                        end - at.location + 1)
                                 withString:value],
      vars, depth + 1);
}
static CGFloat pcc_doc_length(NSString *s, CGFloat basis, CGFloat font,
                              CGFloat fallback) {
  if (!s.length || [s isEqual:@"auto"] || [s isEqual:@"none"] ||
      [s isEqual:@"inherit"])
    return fallback;
  if ([s hasSuffix:@"% "])
    s = pcc_doc_trim(s);
  if ([s hasSuffix:@"%"])
    return s.doubleValue * basis / 100;
  if ([s hasSuffix:@"rem"])
    return s.doubleValue * 16;
  if ([s hasSuffix:@"em"])
    return s.doubleValue * font;
  if (([s hasPrefix:@"min("] || [s hasPrefix:@"max("] ||
       [s hasPrefix:@"clamp("]) && [s hasSuffix:@")"]) {
    BOOL clamp = [s hasPrefix:@"clamp("], minimum = [s hasPrefix:@"min("];
    NSUInteger start = clamp ? 6 : 4;
    NSMutableArray *values = [NSMutableArray array];
    NSInteger depth = 0;
    for (NSUInteger i = start; i < s.length; i++) {
      unichar ch = [s characterAtIndex:i];
      if (ch == '(') depth++;
      if (ch == ')') depth--;
      if ((ch == ',' && depth == 0) || i == s.length-1) {
        NSString *term = pcc_doc_trim([s substringWithRange:NSMakeRange(start, i-start)]);
        CGFloat value = pcc_doc_length(term, basis, font, NAN);
        if (!isfinite(value)) return fallback;
        [values addObject:@(value)];
        start = i+1;
      }
    }
    if (clamp) return values.count == 3 ? MAX([values[0] doubleValue],
        MIN([values[1] doubleValue], [values[2] doubleValue])) : fallback;
    CGFloat result = [values.firstObject doubleValue];
    for (NSNumber *v in values)
      result = minimum ? MIN(result, v.doubleValue) : MAX(result, v.doubleValue);
    return result;
  }
  if ([s hasPrefix:@"calc("] && [s hasSuffix:@")"]) {
    NSString *body = [s substringWithRange:NSMakeRange(5, s.length - 6)];
    NSArray *parts = pcc_doc_words(body);
    CGFloat sum = 0, term = 0, sign = 1;
    BOOL product = NO, divide = NO, haveTerm = NO;
    for (NSString *part in parts) {
      if ([part isEqual:@"+"] || [part isEqual:@"-"]) {
        if (!haveTerm || product) return fallback;
        sum += sign * term;
        sign = [part isEqual:@"-"] ? -1 : 1;
        haveTerm = NO;
      } else if ([part isEqual:@"*"] || [part isEqual:@"/"]) {
        if (!haveTerm || product) return fallback;
        product = YES;
        divide = [part isEqual:@"/"];
      } else {
        CGFloat v = pcc_doc_length(part, basis, font, NAN);
        if (!isfinite(v) || (product && divide && !v)) return fallback;
        term = product ? (divide ? term / v : term * v) : v;
        haveTerm = YES;
        product = NO;
      }
    }
    return haveTerm && !product ? sum + sign * term : fallback;
  }
  NSScanner *scan = [NSScanner scannerWithString:s];
  double v;
  if (![scan scanDouble:&v])
    return fallback;
  return v;
}
static NSColor *pcc_doc_color(NSString *s) {
  s = pcc_doc_trim(s ?: @"");
  if ([s isEqual:@"transparent"])
    return NSColor.clearColor;
  if ([s isEqual:@"white"])
    return NSColor.whiteColor;
  if ([s isEqual:@"black"])
    return NSColor.blackColor;
  if ([s hasPrefix:@"#"]) {
    NSString *h = [s substringFromIndex:1];
    unsigned long long n = 0;
    [[NSScanner scannerWithString:h] scanHexLongLong:&n];
    if (h.length == 3 || h.length == 4) {
      CGFloat r = ((n >> (h.length == 4 ? 12 : 8)) & 15) / 15.0,
              g = ((n >> (h.length == 4 ? 8 : 4)) & 15) / 15.0,
              b = ((n >> (h.length == 4 ? 4 : 0)) & 15) / 15.0,
              a = h.length == 4 ? (n & 15) / 15.0 : 1;
      return [NSColor colorWithSRGBRed:r green:g blue:b alpha:a];
    }
    if (h.length == 6 || h.length == 8) {
      if (h.length == 6)
        n = (n << 8) | 255;
      return [NSColor colorWithSRGBRed:((n >> 24) & 255) / 255.0
                                 green:((n >> 16) & 255) / 255.0
                                  blue:((n >> 8) & 255) / 255.0
                                 alpha:(n & 255) / 255.0];
    }
  }
  if ([s hasPrefix:@"color-mix("]) {
    NSRange rgb = [s rangeOfString:@"rgb("];
    if (rgb.location != NSNotFound) {
      NSRange end =
          [s rangeOfString:@")"
                   options:0
                     range:NSMakeRange(rgb.location, s.length - rgb.location)];
      if (end.location != NSNotFound) {
        NSColor *base = pcc_doc_color([s
            substringWithRange:NSMakeRange(rgb.location,
                                           end.location - rgb.location + 1)]);
        NSString *tail = pcc_doc_trim([s substringFromIndex:end.location + 1]);
        return [base colorWithAlphaComponent:tail.doubleValue / 100];
      }
    }
  }
  if ([s hasPrefix:@"rgb"]) {
    NSRange a = [s rangeOfString:@"("],
            z = [s rangeOfString:@")" options:NSBackwardsSearch];
    if (a.location != NSNotFound && z.location > a.location) {
      NSString *body =
          [s substringWithRange:NSMakeRange(a.location + 1,
                                            z.location - a.location - 1)];
      body = [[body stringByReplacingOccurrencesOfString:@"," withString:@" "]
          stringByReplacingOccurrencesOfString:@"/"
                                    withString:@" "];
      NSArray *v = pcc_doc_words(body);
      if (v.count >= 3)
        return [NSColor colorWithSRGBRed:[v[0] doubleValue] / 255
                                   green:[v[1] doubleValue] / 255
                                    blue:[v[2] doubleValue] / 255
                                   alpha:v.count > 3 ? [v[3] doubleValue] : 1];
    }
  }
  return NSColor.clearColor;
}
@interface PCCDocumentNode : NSObject
@property NSDictionary *source;
// Reused only as immutable cascade results. A child with no declarations
// can share the parent's inherited subset with its siblings.
@property NSDictionary *style, *inherited;
@property NSFont *font;
@property NSData *vectorSource;
@property NSMutableArray<PCCDocumentNode *> *children;
@property (weak) PCCDocumentNode *container;
@property NSRect frame, layoutFrame;
@property NSPoint scroll;
@property BOOL hasLayout, measured;
@property CGFloat measuredWidth, backingScale;
@property NSSize measuredSize;
@property BOOL hidden, invisible, hasEditor;
@property NSImage *vector;
@property BOOL svgTransformKnown;
@property NSSize svgScale;
@property CGFloat fontSize, lineHeight, letterSpacing, opacity, ownOpacity;
@end
@implementation PCCDocumentNode
@end
@interface PCCDocumentImage : NSObject
@property NSImage *image;
@property NSString *aspect;
@end
@implementation PCCDocumentImage
@end
@interface PCCSvgRoot : NSObject <NSXMLParserDelegate>
@property NSString *aspect;
@end
@implementation PCCSvgRoot
- (void)parser:(NSXMLParser *)parser
    didStartElement:(NSString *)name
       namespaceURI:(NSString *)uri
      qualifiedName:(NSString *)qualified
         attributes:(NSDictionary<NSString *, NSString *> *)attributes {
  if ([name isEqual:@"svg"])
    self.aspect = attributes[@"preserveAspectRatio"] ?: @"xMidYMid meet";
  [parser abortParsing];
}
@end
static NSString *pcc_doc_svg_aspect(NSData *encoded) {
  NSString *text =
      [[NSString alloc] initWithData:encoded encoding:NSUTF8StringEncoding];
  if (!text ||
      [text rangeOfString:@"<!DOCTYPE" options:NSCaseInsensitiveSearch]
              .location != NSNotFound ||
      [text rangeOfString:@"<!ENTITY" options:NSCaseInsensitiveSearch]
              .location != NSNotFound)
    return nil;
  PCCSvgRoot *root = [PCCSvgRoot new];
  NSXMLParser *parser = [[NSXMLParser alloc] initWithData:encoded];
  parser.shouldResolveExternalEntities = NO;
  parser.delegate = root;
  [parser parse];
  return root.aspect;
}
@interface PCCPasswordFormatter : NSFormatter
@end
@implementation PCCPasswordFormatter
- (NSString *)stringForObjectValue:(id)value { return value; }
- (BOOL)getObjectValue:(out id *)value forString:(NSString *)string
       errorDescription:(out NSString **)error {
  if (value) *value = string;
  return string.length <= 4096;
}
- (BOOL)isPartialStringValid:(NSString *)text newEditingString:(NSString **)replacement
            errorDescription:(NSString **)error {
  return text.length <= 4096;
}
@end
@interface PCCDocumentSecureField : NSSecureTextField
@property CGFloat fragmentPadding;
@end
@interface PCCDocumentView : NSView <NSTextFieldDelegate, NSTextInputClient>
@property PCCDocumentSecureField *password;
@property BOOL alphaCanvas;
@property NSInteger passwordNode;
@property BOOL edited;
@property NSArray<PCCDocumentNode *> *nodes;
@property NSDictionary *images;
@property NSString *status;
@property NSNumber *firstMouse;
@property NSMutableIndexSet *enabledButtons;
@property NSInteger pressedButton;
@property NSInteger pendingButton;
@property NSMutableArray<NSDictionary *> *actions;
@property NSInteger editable;
@property NSDictionary *caret;
@property NSRect caretRect;
@property NSView *insertion;
@property NSString *marked;
@property NSRange markedSelection;
@property CGFloat sourceWidth, sourceHeight;
@end
// CSS matches 400..500 against faces up to 500, then lighter faces,
// before trying heavier weights. AppKit's closest descriptor can instead
// choose Bold for a Medium request in a family with just Regular and Bold.
static CGFloat pcc_doc_weight_rank(CGFloat wanted, CGFloat found) {
  if (wanted < NSFontWeightRegular)
    return found <= wanted ? wanted - found : 4 + found - wanted;
  if (wanted > NSFontWeightMedium)
    return found >= wanted ? found - wanted : 4 + wanted - found;
  if (found >= wanted && found <= NSFontWeightMedium) return found - wanted;
  return found < wanted ? 4 + wanted - found : 8 + found - wanted;
}
static NSFont *pcc_doc_family(NSString *family, CGFloat size, NSFontWeight weight) {
  NSFontManager *manager = NSFontManager.sharedFontManager;
  NSFont *best = nil;
  CGFloat rank = CGFLOAT_MAX;
  for (NSArray *face in [manager availableMembersOfFontFamily:family]) {
    if (face.count < 4 || ([face[3] unsignedIntegerValue] & NSItalicFontMask)) continue;
    NSFont *candidate = [NSFont fontWithName:face[0] size:size];
    if (!candidate || [candidate.familyName caseInsensitiveCompare:family] != NSOrderedSame) continue;
    NSDictionary *traits = [candidate.fontDescriptor objectForKey:NSFontTraitsAttribute];
    CGFloat priority = pcc_doc_weight_rank(weight, [traits[NSFontWeightTrait] doubleValue]);
    if (priority < rank) { best = candidate; rank = priority; }
    if (!rank) break;
  }
  return best;
}
static NSFont *pcc_doc_system_font(CGFloat size, CGFloat css, NSFontWeight weight, CGFloat scale) {
  NSFont *base = [NSFont systemFontOfSize:size weight:css >= 600 ? NSFontWeightBold : NSFontWeightRegular];
  // Start at the regular or bold face. A named Medium instance has weight
  // 510 on some systems, and is a different face from a CSS weight of 500.
  if (css >= 1 && css <= 1000 && css != 400 && css != 700) {
    NSDictionary *axes = CFBridgingRelease(CTFontCopyVariation((__bridge CTFontRef)base));
    NSMutableDictionary *values = [axes mutableCopy] ?: [NSMutableDictionary dictionary];
    values[@(0x77676874)] = @(css); // OpenType wght
    NSFontDescriptor *descriptor = [base.fontDescriptor fontDescriptorByAddingAttributes:@{
      (__bridge NSString *)kCTFontVariationAttribute:values
    }];
    base = [NSFont fontWithDescriptor:descriptor size:size] ?: [NSFont systemFontOfSize:size weight:weight];
  }
  if (scale > 1) {
    // Retain the realized optical size and weight in the graphics face
    // when the backing store scales glyphs to a different device size.
    CGFontRef graphics = CTFontCopyGraphicsFont((__bridge CTFontRef)base, NULL);
    if (graphics) {
      NSFont *realized = CFBridgingRelease(CTFontCreateWithGraphicsFont(graphics, size, NULL, NULL));
      CGFontRelease(graphics);
      if (realized) base = realized;
    }
  }
  return base;
}
// Resolve a CSS family list in order. An unavailable face must not
// silently become the system font ahead of a later installed family.
static NSFont *pcc_doc_font(PCCDocumentNode *n) {
  if (n.font) return n.font;
  CGFloat size = n.fontSize > 0 ? n.fontSize : 16;
  CGFloat css = [n.style[@"font-weight"] doubleValue];
  if (!css) css = [n.style[@"font-weight"] isEqual:@"bold"] ? 700 : 400;
  NSFontWeight weight = css <= 300 ? NSFontWeightLight :
      css >= 700 ? NSFontWeightBold : css >= 600 ? NSFontWeightSemibold :
      css >= 500 ? NSFontWeightMedium : NSFontWeightRegular;
  NSString *list = n.style[@"font-family"] ?: @"";
  NSFont *font = nil;
  NSUInteger start = 0;
  unichar quote = 0;
  for (NSUInteger i = 0; i <= list.length; i++) {
    unichar c = i < list.length ? [list characterAtIndex:i] : ',';
    if (c == '\\') { ++i; continue; }
    if (quote) { if (c == quote) quote = 0; continue; }
    if (c == '"' || c == '\'') { quote = c; continue; }
    if (c != ',') continue;
    NSString *family = pcc_doc_trim([list substringWithRange:NSMakeRange(start, i - start)]);
    start = i + 1;
    family = [family stringByTrimmingCharactersInSet:
              [NSCharacterSet characterSetWithCharactersInString:@"\"'"]];
    if (!family.length) continue;
    NSString *lower = family.lowercaseString;
    if ([@[@"-apple-system", @"blinkmacsystemfont", @"system-ui", @"ui-sans-serif", @"sans-serif"]
         containsObject:lower]) break;
    if ([lower isEqual:@"ui-monospace"]) {
      font = [NSFont monospacedSystemFontOfSize:size weight:weight];
      break;
    }
    if ([lower isEqual:@"monospace"]) family = @"Menlo";
    if ([lower isEqual:@"serif"]) family = @"Times";
    NSString *selected = nil;
    for (NSString *available in NSFontManager.sharedFontManager.availableFontFamilies) {
      if ([available caseInsensitiveCompare:family] == NSOrderedSame) {
        selected = available;
        break;
      }
    }
    if (!selected) continue;
    font = pcc_doc_family(selected, size, weight);
    if (font) break;
  }
  n.font = font ?: pcc_doc_system_font(size, css, weight, n.backingScale);
  return n.font;
}
static NSDictionary *pcc_doc_placeholder_attributes(PCCDocumentNode *node) {
  NSString *source = node.style[@"::placeholder/color"];
  if ([source isEqual:@"inherit"] || [source.lowercaseString isEqual:@"currentcolor"])
    source = node.style[@"color"] ?: @"black";
  NSColor *ink = source ? pcc_doc_color(source) : NSColor.placeholderTextColor;
  CGFloat opacity = pcc_doc_length(node.style[@"::placeholder/opacity"], 1, node.fontSize, 1);
  return @{NSFontAttributeName:pcc_doc_font(node),
           NSForegroundColorAttributeName:[ink colorWithAlphaComponent:ink.alphaComponent * MAX(0, MIN(1, opacity))]};
}
static BOOL pcc_doc_inline(PCCDocumentNode *n) {
  NSString *tag = n.source[@"tag"], *display = n.style[@"display"];
  return
      [n.source[@"name"] isEqual:@"#text"] || [display isEqual:@"inline"] ||
      (!display && [@[ @"span", @"em", @"strong", @"a", @"b", @"i", @"label" ]
                       containsObject:tag]);
}
static BOOL pcc_doc_fully_clipped(PCCDocumentNode *node) {
  return [node.style[@"clip-path"] isEqual:@"inset(50%)"];
}
static NSString *pcc_doc_run_text(PCCDocumentNode *n, NSString *value) {
  if ([n.style[@"white-space"] isEqual:@"pre-wrap"] || [n.style[@"white-space"] isEqual:@"pre"]) return value;
  // Collapsible CSS whitespace excludes the no-break space.
  return [value stringByReplacingOccurrencesOfString:@"[ \\t\\n\\r\\f]+" withString:@" "
                   options:NSRegularExpressionSearch range:NSMakeRange(0, value.length)];
}
static void pcc_doc_append_runs(PCCDocumentNode *n, NSMutableAttributedString *text,
                                PCCDocumentNode *subject, NSUInteger *origin, CGFloat groupOpacity) {
  if (n.hidden || pcc_doc_fully_clipped(n))
    return;
  NSString *value = n.source[@"text"];
  if ([n.source[@"name"] isEqual:@"#text"] && value.length) {
    if (subject == n && origin) *origin = text.length;
    value = pcc_doc_run_text(n, value);
    NSColor *color = pcc_doc_color(n.style[@"color"] ?: @"black");
    NSMutableDictionary *attributes = [@{
      NSFontAttributeName : pcc_doc_font(n),
      NSForegroundColorAttributeName : [color colorWithAlphaComponent:color.alphaComponent *
          (n.invisible || !groupOpacity ? 0 : n.opacity / groupOpacity)]
    } mutableCopy];
    // Core Text applies tracking after shaping, once per character cluster.
    if (n.letterSpacing != 0)
      attributes[(__bridge NSString *)kCTTrackingAttributeName] = @(n.letterSpacing);
    [text appendAttributedString:[[NSAttributedString alloc] initWithString:value attributes:attributes]];
  }
  for (PCCDocumentNode *child in n.children)
    pcc_doc_append_runs(child, text, subject, origin, groupOpacity);
}
static void pcc_doc_runs(PCCDocumentNode *n, NSMutableAttributedString *text) {
  pcc_doc_append_runs(n, text, nil, NULL, n.opacity);
}
static BOOL pcc_doc_textbox(PCCDocumentNode *n) {
  NSString *display = n.style[@"display"];
  BOOL items = [display isEqual:@"flex"] || [display isEqual:@"inline-flex"] ||
               [display isEqual:@"grid"];
  BOOL some = NO;
  for (PCCDocumentNode *c in n.children) {
    if (c.hidden)
      continue;
    if ((items && ![c.source[@"name"] isEqual:@"#text"]) || !pcc_doc_inline(c))
      return NO;
    some = YES;
  }
  return some || [n.source[@"name"] isEqual:@"#text"];
}
static CGFloat pcc_doc_edge(PCCDocumentNode *n, NSString *kind, NSString *side,
                            CGFloat basis) {
  return pcc_doc_length(
      n.style[[NSString stringWithFormat:@"%@-%@", kind, side]], basis,
      n.fontSize, 0);
}
// Share line boundaries between intrinsic sizing and painting. Core Text
// keeps composed characters together and honors explicit line breaks.
static NSArray<NSValue *> *pcc_doc_lines(PCCDocumentNode *n,
                                         NSAttributedString *text, CGFloat width) {
  NSString *white = n.style[@"white-space"];
  BOOL preserve = [white isEqual:@"pre-wrap"] || [white isEqual:@"pre"];
  if ([white isEqual:@"nowrap"] || text.length == 0 ||
      (!preserve && text.size.width <= width + 0.00001))
    return @[[NSValue valueWithRange:NSMakeRange(0, text.length)]];
  CTTypesetterRef setter = CTTypesetterCreateWithAttributedString(
      (__bridge CFAttributedStringRef)text);
  if ([white isEqual:@"pre"]) width = CGFLOAT_MAX;
  CFStringTokenizerRef breaks = NULL;
  if (!preserve && ![n.style[@"overflow-wrap"] isEqual:@"anywhere"] &&
      ![n.style[@"overflow-wrap"] isEqual:@"break-word"] && ![n.style[@"word-break"] isEqual:@"break-all"])
    breaks = CFStringTokenizerCreate(NULL, (__bridge CFStringRef)text.string, CFRangeMake(0, text.length),
                                     kCFStringTokenizerUnitLineBreak, NULL);
  NSMutableArray<NSValue *> *lines = [NSMutableArray array];
  NSUInteger start = 0;
  while (start < text.length) {
    CFIndex count = CTTypesetterSuggestLineBreak(setter, start, MAX(1, width));
    if (count <= 0)
      count = [text.string rangeOfComposedCharacterSequenceAtIndex:start].length;
    NSUInteger end = start + count;
    if (!preserve) {
      // A typesetter can force a break between two letters when the
      // first word alone overflows. Normal wrapping preserves that word.
      NSString *string = text.string;
      if (breaks && end < text.length && CFStringTokenizerGoToTokenAtIndex(breaks, start)) {
        CFRange first = CFStringTokenizerGetCurrentTokenRange(breaks);
        if (first.location >= 0) end = MAX(end, (NSUInteger)(first.location + first.length));
      }
      while (start < end && [string characterAtIndex:start] == ' ') start++;
      NSUInteger painted = end;
      while (painted > start && [string characterAtIndex:painted-1] == ' ') painted--;
      if (painted > start)
        [lines addObject:[NSValue valueWithRange:NSMakeRange(start, painted-start)]];
    } else {
      [lines addObject:[NSValue valueWithRange:NSMakeRange(start, count)]];
    }
    start = end;
  }
  if (breaks) CFRelease(breaks);
  CFRelease(setter);
  return lines;
}
static CGFloat pcc_doc_gap(PCCDocumentNode *n, BOOL row, CGFloat basis) {
  NSArray *gap = pcc_doc_words(n.style[@"gap"]);
  NSString *value = n.style[row ? @"column-gap" : @"row-gap"];
  if (!value) value = row ? gap.lastObject : gap.firstObject;
  return pcc_doc_length(value, basis, n.fontSize, 0);
}
static BOOL pcc_doc_out_of_flow(PCCDocumentNode *node) {
  NSString *position = node.style[@"position"];
  return [position isEqual:@"absolute"] || [position isEqual:@"fixed"];
}
// Resolve CSS border widths to the window's device pixels, including the
// minimum one-device-pixel stroke for a strictly positive declaration.
static void pcc_doc_backing(NSArray<PCCDocumentNode *> *nodes, CGFloat scale) {
  if (!nodes.count) return;
  scale = MAX(1, scale);
  if (nodes.firstObject.backingScale == scale) return;
  for (PCCDocumentNode *node in nodes) {
    node.backingScale = scale;
    node.font = nil;
    node.measured = NO;
    node.hasLayout = NO;
  }
}
static CGFloat pcc_doc_border(PCCDocumentNode *n, CGFloat width) {
  NSString *style = n.style[@"border-style"];
  if ([style isEqual:@"none"] || [style isEqual:@"hidden"]) return 0;
  CGFloat border = pcc_doc_length(n.style[@"border-width"], width, n.fontSize, 0);
  CGFloat scale = MAX(1, n.backingScale);
  return border > 0 ? MAX(1, floor(border * scale)) / scale : 0;
}
// A reserved vertical scrollbar reduces client width even when the
// scrollport is empty. An author can hide it or size its pseudo-element.
static CGFloat pcc_doc_gutter(PCCDocumentNode *n, CGFloat width) {
  NSString *overflow = n.style[@"overflow-y"];
  if (![@[@"auto", @"scroll", @"hidden"] containsObject:overflow ?: @""] ||
      [n.style[@"scrollbar-width"] isEqual:@"none"] ||
      [n.style[@"::-webkit-scrollbar/display"] isEqual:@"none"]) return 0;
  if (![overflow isEqual:@"scroll"] &&
      ![pcc_doc_words(n.style[@"scrollbar-gutter"]) containsObject:@"stable"]) return 0;
  return MIN(width, MAX(0, pcc_doc_length(n.style[@"::-webkit-scrollbar/width"],
                                         width, n.fontSize, 0)));
}
static CGFloat pcc_doc_leading_gutter(PCCDocumentNode *n, CGFloat width) {
  return [pcc_doc_words(n.style[@"scrollbar-gutter"]) containsObject:@"both-edges"]
      ? pcc_doc_gutter(n, width) : 0;
}
static CGFloat pcc_doc_gutters(PCCDocumentNode *n, CGFloat width) {
  CGFloat end = pcc_doc_gutter(n, width);
  return end ? end + pcc_doc_leading_gutter(n, width) : 0;
}
static CGFloat pcc_doc_radius(PCCDocumentNode *n) {
  // Equal corner radii scale as a pair when either pair of arcs overlaps.
  // Independent per-axis clamping would turn a capsule into an ellipse.
  CGFloat r = pcc_doc_length(n.style[@"border-radius"], n.frame.size.width, n.fontSize, 0);
  return MAX(0, MIN(r, MIN(n.frame.size.width, n.frame.size.height) / 2));
}
static NSSize pcc_doc_measure(PCCDocumentNode *n, CGFloat width) {
  if (n.hidden)
    return NSZeroSize;
  // A committed tree owns its text, stylesheet and inherited font metrics.
  // Intrinsic sizing is independent of the frame assigned by the parent.
  if (n.measured && n.measuredWidth == width)
    return n.measuredSize;
  CGFloat pl = pcc_doc_edge(n, @"padding", @"left", width),
          pr = pcc_doc_edge(n, @"padding", @"right", width),
          pt = pcc_doc_edge(n, @"padding", @"top", width),
          pb = pcc_doc_edge(n, @"padding", @"bottom", width);
  CGFloat w = 0, h = 0;
  CGFloat limit = pcc_doc_length(n.style[@"max-width"], width, n.fontSize, CGFLOAT_MAX);
  CGFloat assigned = pcc_doc_length(n.style[@"width"], width, n.fontSize, width);
  CGFloat border = pcc_doc_border(n, width);
  CGFloat reserved = pcc_doc_gutters(n, width);
  CGFloat available = MAX(0, MIN(assigned, limit) - pl - pr - 2 * border - reserved);
  if ([n.source[@"tag"] isEqual:@"img"] || [n.source[@"tag"] isEqual:@"svg"]) {
    w = [n.source[@"attributes"][@"width"] doubleValue];
    h = [n.source[@"attributes"][@"height"] doubleValue];
  } else if (pcc_doc_textbox(n)) {
    NSMutableAttributedString *text =
        [[NSMutableAttributedString alloc] initWithString:@""];
    pcc_doc_runs(n, text);
    NSArray<NSValue *> *lines = pcc_doc_lines(n, text, available);
    for (NSValue *part in lines)
      w = MAX(w, [text attributedSubstringFromRange:part.rangeValue].size.width);
    if ([n.style[@"white-space"] isEqual:@"pre-wrap"])
      w = MIN(available, ceil(w));
    else if (lines.count > 1)
      w = MAX(available, w);
    h = n.lineHeight * lines.count;
  } else {
    BOOL flex = [n.style[@"display"] isEqual:@"flex"] ||
                [n.style[@"display"] isEqual:@"inline-flex"];
    BOOL row = flex && ![n.style[@"flex-direction"] isEqual:@"column"];
    CGFloat gap = flex ? pcc_doc_gap(n, row, row ? available : 0) : 0;
    NSUInteger count = 0;
    for (PCCDocumentNode *c in n.children) {
      if (c.hidden || pcc_doc_out_of_flow(c) || ([c.source[@"name"] isEqual:@"#text"] &&
                       !pcc_doc_trim(c.source[@"text"]).length))
        continue;
      NSSize size = pcc_doc_measure(c, available);
      CGFloat height = size.height + pcc_doc_edge(c, @"margin", @"top", available) +
                       pcc_doc_edge(c, @"margin", @"bottom", available);
      CGFloat space = count++ ? gap : 0;
      CGFloat outer = size.width + pcc_doc_edge(c, @"margin", @"left", available) +
                      pcc_doc_edge(c, @"margin", @"right", available);
      w = row ? w + space + outer : MAX(w, outer);
      h = row ? MAX(h, height) : h + space + height;
    }
  }
  w = MIN(limit, pcc_doc_length(n.style[@"width"], width, n.fontSize, w + pl + pr + 2 * border + reserved));
  // Percentage heights cannot resolve against an indefinite containing
  // block during intrinsic sizing. Resolve them in the layout pass.
  NSString *height = n.style[@"height"];
  h = [height hasSuffix:@"%"] ? h + pt + pb + 2 * border
                               : pcc_doc_length(height, 0, n.fontSize, h + pt + pb + 2 * border);
  h = MAX(h, pcc_doc_length(n.style[@"min-height"], 0, n.fontSize, 0));
  h = MIN(h, pcc_doc_length(n.style[@"max-height"], 0, n.fontSize, CGFLOAT_MAX));
  n.measuredSize = NSMakeSize(MAX(0, w), MAX(0, h));
  n.measuredWidth = width;
  n.measured = YES;
  return n.measuredSize;
}
static NSRect pcc_doc_inner(PCCDocumentNode *n) {
  CGFloat pl = pcc_doc_edge(n, @"padding", @"left", n.frame.size.width),
          pr = pcc_doc_edge(n, @"padding", @"right", n.frame.size.width),
          pt = pcc_doc_edge(n, @"padding", @"top", n.frame.size.width),
          pb = pcc_doc_edge(n, @"padding", @"bottom", n.frame.size.width);
  CGFloat border = pcc_doc_border(n, n.frame.size.width);
  CGFloat gutter = pcc_doc_gutter(n, n.frame.size.width);
  CGFloat leading = gutter ? pcc_doc_leading_gutter(n, n.frame.size.width) : 0;
  return NSMakeRect(n.frame.origin.x + pl + border + leading - n.scroll.x,
                    n.frame.origin.y + pt + border - n.scroll.y,
                    MAX(0, n.frame.size.width - pl - pr - 2 * border - leading - gutter),
                    MAX(0, n.frame.size.height - pt - pb - 2 * border));
}
// Resolve explicit fixed and fractional tracks, including minmax(0, 1fr).
// Keep one start coordinate per grid line so adjacent tracks share edges.
static NSArray<NSNumber *> *pcc_doc_grid_lines(NSString *definition, CGFloat size,
                                                CGFloat font) {
  NSArray *tracks = pcc_doc_words(definition);
  if (!tracks.count) return @[@0, @(size)];
  NSMutableArray *fixed = [NSMutableArray array], *weights = [NSMutableArray array];
  CGFloat used = 0, total = 0;
  for (NSString *track in tracks) {
    NSString *upper = track;
    if ([track hasPrefix:@"minmax("] && [track hasSuffix:@")"]) {
      NSString *body = [track substringWithRange:NSMakeRange(7, track.length - 8)];
      upper = pcc_doc_trim([body componentsSeparatedByString:@","].lastObject);
    }
    BOOL fractional = [upper hasSuffix:@"fr"];
    CGFloat weight = fractional ? MAX(0, upper.doubleValue) : 0;
    CGFloat length = fractional ? 0 : MAX(0, pcc_doc_length(upper, size, font, 0));
    [fixed addObject:@(length)];
    [weights addObject:@(weight)];
    total += weight;
    used += length;
  }
  NSMutableArray *lines = [NSMutableArray arrayWithObject:@0];
  CGFloat step = total ? MAX(0, size - used) / total : 0, cursor = 0;
  for (NSUInteger i = 0; i < tracks.count; i++) {
    cursor += [fixed[i] doubleValue] + step * [weights[i] doubleValue];
    [lines addObject:@(cursor)];
  }
  return lines;
}
// A positioned descendant has a containing block even when it contributes
// neither a flex gap nor a grid track. Fixed boxes use the document viewport.
static NSRect pcc_doc_positioned_frame(PCCDocumentNode *node, NSRect fallback) {
  PCCDocumentNode *owner = node.container;
  BOOL fixed = [node.style[@"position"] isEqual:@"fixed"];
  while (owner.container &&
         (fixed || !owner.style[@"position"] || [owner.style[@"position"] isEqual:@"static"]))
    owner = owner.container;
  NSRect block = owner.frame;
  if (!fixed) block = NSOffsetRect(block, -owner.scroll.x, -owner.scroll.y);
  CGFloat left = pcc_doc_length(node.style[@"left"], block.size.width, node.fontSize, NAN);
  CGFloat right = pcc_doc_length(node.style[@"right"], block.size.width, node.fontSize, NAN);
  CGFloat top = pcc_doc_length(node.style[@"top"], block.size.height, node.fontSize, NAN);
  CGFloat bottom = pcc_doc_length(node.style[@"bottom"], block.size.height, node.fontSize, NAN);
  // Insets position the margin box. Percentage margins on both axes use
  // the containing block's inline size.
  CGFloat ml = pcc_doc_edge(node, @"margin", @"left", block.size.width);
  CGFloat mr = pcc_doc_edge(node, @"margin", @"right", block.size.width);
  CGFloat mt = pcc_doc_edge(node, @"margin", @"top", block.size.width);
  CGFloat mb = pcc_doc_edge(node, @"margin", @"bottom", block.size.width);
  NSSize natural = pcc_doc_measure(node, block.size.width);
  CGFloat w = pcc_doc_length(node.style[@"width"], block.size.width, node.fontSize,
                            isfinite(left + right) ? MAX(0, block.size.width - left - right - ml - mr) : natural.width);
  CGFloat h = pcc_doc_length(node.style[@"height"], block.size.height, node.fontSize,
                            isfinite(top + bottom) ? MAX(0, block.size.height - top - bottom - mt - mb) : natural.height);
  CGFloat x = isfinite(left) ? NSMinX(block) + left + ml :
              isfinite(right) ? NSMaxX(block) - right - w - mr : NSMinX(fallback) + ml;
  CGFloat y = isfinite(top) ? NSMinY(block) + top + mt :
              isfinite(bottom) ? NSMaxY(block) - bottom - h - mb : NSMinY(fallback) + mt;
  return NSMakeRect(x, y, w, h);
}
// Resolve percentage translations against the element's own border box.
// Keep the untransformed assignment for layout caching and scroll reflow.
static NSPoint pcc_doc_translation(PCCDocumentNode *node, NSSize size) {
  NSString *transform = node.style[@"transform"];
  if (!transform.length || [transform isEqual:@"none"]) return NSZeroPoint;
  NSPoint offset = NSZeroPoint;
  for (NSString *part in pcc_doc_words(transform)) {
    NSRange open = [part rangeOfString:@"("];
    if (open.location == NSNotFound || ![part hasSuffix:@")"]) return NSZeroPoint;
    NSString *op = [part substringToIndex:open.location].lowercaseString;
    NSString *arguments = [part substringWithRange:NSMakeRange(NSMaxRange(open), part.length - NSMaxRange(open) - 1)];
    NSArray *args = [arguments componentsSeparatedByString:@","];
    CGFloat x = 0, y = 0;
    if ([op isEqual:@"translatey"] && args.count == 1) {
      y = pcc_doc_length(pcc_doc_trim(args[0]), size.height, node.fontSize, NAN);
    } else if (([op isEqual:@"translatex"] && args.count == 1) ||
               ([op isEqual:@"translate"] && args.count <= 2) ||
               ([op isEqual:@"translate3d"] && args.count == 3 &&
                pcc_doc_length(pcc_doc_trim(args[2]), 0, node.fontSize, NAN) == 0)) {
      x = pcc_doc_length(pcc_doc_trim(args[0]), size.width, node.fontSize, NAN);
      if (args.count >= 2)
        y = pcc_doc_length(pcc_doc_trim(args[1]), size.height, node.fontSize, NAN);
    } else return NSZeroPoint;
    if (!isfinite(x) || !isfinite(y)) return NSZeroPoint;
    offset.x += x;
    offset.y += y;
  }
  return offset;
}
static void pcc_doc_layout(PCCDocumentNode *n, NSRect frame) {
  // Layout, drawing and synchronous box queries share the same immutable
  // tree. A resize changes the frame. A document commit replaces every node.
  if (n.hasLayout && NSEqualPoints(n.layoutFrame.origin, frame.origin) &&
      NSEqualSizes(n.layoutFrame.size, frame.size)) return;
  n.hasLayout = YES;
  n.layoutFrame = frame;
  NSPoint offset = pcc_doc_translation(n, frame.size);
  n.frame = NSOffsetRect(frame, offset.x, offset.y);
  if (n.hidden || pcc_doc_textbox(n) || [n.source[@"tag"] isEqual:@"img"] ||
      [n.source[@"tag"] isEqual:@"svg"])
    return;
  NSRect box = pcc_doc_inner(n);
  NSString *display = n.style[@"display"] ?: @"block";
  NSMutableArray *children = [NSMutableArray array];
  for (PCCDocumentNode *c in n.children) {
    if (c.hidden || ([c.source[@"name"] isEqual:@"#text"] &&
                     !pcc_doc_trim(c.source[@"text"]).length)) continue;
    if (pcc_doc_out_of_flow(c))
      pcc_doc_layout(c, pcc_doc_positioned_frame(c, box));
    else
      [children addObject:c];
  }
  if ([display isEqual:@"grid"]) {
    NSArray<NSNumber *> *xs = pcc_doc_grid_lines(n.style[@"grid-template-columns"],
                                                    box.size.width, n.fontSize);
    NSArray<NSNumber *> *ys = pcc_doc_grid_lines(n.style[@"grid-template-rows"],
                                                    box.size.height, n.fontSize);
    NSInteger columns = xs.count - 1, rows = ys.count - 1, automatic = 0;
    for (PCCDocumentNode *c in children) {
      NSArray *area = [c.style[@"grid-area"] componentsSeparatedByString:@"/"];
      NSString *col = c.style[@"grid-column"], *line = c.style[@"grid-row"];
      NSInteger column = col ? col.integerValue : (area.count > 1 ? [area[1] integerValue] : 0);
      NSInteger row = line ? line.integerValue : (area.count ? [area[0] integerValue] : 0);
      row = row > 0 ? MIN(row, rows) - 1 : MIN(automatic / columns, rows - 1);
      column = column > 0 ? MIN(column, columns) - 1 : automatic % columns;
      BOOL span = [[col componentsSeparatedByString:@"/"].lastObject integerValue] == -1;
      NSInteger end = span ? columns : column + 1;
      automatic = MAX(automatic, row * columns + end);
      CGFloat x = box.origin.x + xs[column].doubleValue;
      CGFloat y = box.origin.y + ys[row].doubleValue;
      CGFloat cw = xs[end].doubleValue - xs[column].doubleValue;
      CGFloat rh = ys[row+1].doubleValue - ys[row].doubleValue;
      NSSize natural = pcc_doc_measure(c, cw);
      BOOL center = [n.style[@"justify-items"] isEqual:@"center"];
      NSString *align = c.style[@"align-self"] ?: n.style[@"align-items"];
      BOOL stretch = !align || [align isEqual:@"stretch"] || [align isEqual:@"normal"];
      // Intrinsic contributions must contain the complete shaped advance.
      // Resolve that width before dividing the free space in layout units,
      // with an odd unit left on the trailing side of a centered grid item.
      CGFloat units = 64 * MAX(1, n.backingScale);
      CGFloat intrinsic = ceil(natural.width * units) / units;
      CGFloat w = pcc_doc_length(c.style[@"width"], cw, c.fontSize,
                                 center ? MIN(intrinsic, cw) : cw);
      CGFloat h = pcc_doc_length(c.style[@"height"], rh, c.fontSize,
                                 stretch ? rh : natural.height);
      if (center) x += floor((cw - w) * units / 2) / units;
      if ([align isEqual:@"center"]) y += (rh - h) / 2;
      pcc_doc_layout(c, NSMakeRect(x, y, w, h));
    }
    return;
  }
  if ([display isEqual:@"flex"] || [display isEqual:@"inline-flex"]) {
    BOOL column = [n.style[@"flex-direction"] isEqual:@"column"];
    CGFloat axis = column ? box.size.height : box.size.width,
            gap = pcc_doc_gap(n, !column, axis),
            fixed = gap * MAX(0, (NSInteger)children.count - 1), grow = 0;
    NSString *start = column ? @"margin-top" : @"margin-left";
    NSString *end = column ? @"margin-bottom" : @"margin-right";
    NSString *near = column ? @"margin-left" : @"margin-top";
    NSString *far = column ? @"margin-right" : @"margin-bottom";
    NSUInteger autoMargins = 0;
    NSMutableArray *bases = [NSMutableArray array],
                   *grows = [NSMutableArray array];
    for (PCCDocumentNode *c in children) {
      NSSize natural = pcc_doc_measure(c, box.size.width);
      NSArray *flex = pcc_doc_words(c.style[@"flex"] ?: @"");
      CGFloat g = flex.count ? [flex[0] doubleValue] : 0;
      NSString *basis = flex.count > 2 ? flex[2] : nil;
      CGFloat size = pcc_doc_length(basis, axis, c.fontSize, NAN);
      if (isnan(size)) {
        NSString *length = c.style[column ? @"height" : @"width"];
        // An auto-height column that is intrinsically sized must not use
        // its own measured height to inflate a percentage-sized descendant.
        BOOL intrinsic = column && [length hasSuffix:@"%"] &&
                         (!n.style[@"height"] || [n.style[@"height"] isEqual:@"auto"]) &&
                         [n.style[@"flex"] doubleValue] == 0;
        CGFloat base = g > 0 ? 0 : column ? natural.height : natural.width;
        size = intrinsic ? base : pcc_doc_length(length, axis, c.fontSize, base);
      }
      [bases addObject:@(size)];
      [grows addObject:@(g)];
      fixed += size + pcc_doc_length(c.style[start], box.size.width, c.fontSize, 0) +
               pcc_doc_length(c.style[end], box.size.width, c.fontSize, 0);
      autoMargins += [c.style[start] isEqual:@"auto"] + [c.style[end] isEqual:@"auto"];
      grow += g;
    }
    CGFloat margin = !grow && autoMargins ? MAX(0, axis - fixed) / autoMargins : 0;
    CGFloat offset = 0;
    if (grow == 0 && !autoMargins && [n.style[@"justify-content"] isEqual:@"center"])
      offset = MAX(0, axis - fixed) / 2;
    if (grow == 0 && !autoMargins && [n.style[@"justify-content"] isEqual:@"space-between"] &&
        children.count > 1)
      gap += MAX(0, axis - fixed) / (children.count - 1);
    for (NSUInteger i = 0; i < children.count; i++) {
      PCCDocumentNode *c = children[i];
      CGFloat size =
          [bases[i] doubleValue] +
          (grow > 0 ? MAX(0, axis - fixed) * [grows[i] doubleValue] / grow : 0);
      NSSize natural = pcc_doc_measure(c, box.size.width);
      NSString *align = c.style[@"align-self"];
      if (!align || [align isEqual:@"auto"]) align = n.style[@"align-items"];
      BOOL stretch = !align || [align isEqual:@"normal"] || [align isEqual:@"stretch"];
      BOOL center = [align isEqual:@"center"];
      BOOL atEnd = [@[@"end", @"flex-end", @"self-end"] containsObject:align ?: @""];
      offset += [c.style[start] isEqual:@"auto"] ? margin :
                pcc_doc_length(c.style[start], box.size.width, c.fontSize, 0);
      CGFloat before = pcc_doc_length(c.style[near], box.size.width, c.fontSize, 0);
      CGFloat after = pcc_doc_length(c.style[far], box.size.width, c.fontSize, 0);
      CGFloat cross = column ? box.size.width : box.size.height;
      CGFloat available = MAX(0, cross - before - after);
      CGFloat cs = pcc_doc_length(
          c.style[column ? @"width" : @"height"], cross, c.fontSize,
          stretch ? available : (column ? natural.width : natural.height));
      cs = MIN(cs, pcc_doc_length(c.style[column ? @"max-width" : @"max-height"],
                                  cross, c.fontSize, CGFLOAT_MAX));
      CGFloat shift = before + (center ? (available - cs) / 2 : atEnd ? available - cs : 0);
      NSRect child = column ? NSMakeRect(box.origin.x + shift, box.origin.y + offset, cs, size)
                            : NSMakeRect(box.origin.x + offset, box.origin.y + shift, size, cs);
      pcc_doc_layout(c, child);
      offset += size + gap + ([c.style[end] isEqual:@"auto"] ? margin :
                               pcc_doc_length(c.style[end], box.size.width, c.fontSize, 0));
    }
    return;
  }
  CGFloat y = box.origin.y;
  for (PCCDocumentNode *c in children) {
    NSSize natural = pcc_doc_measure(c, box.size.width);
    CGFloat top = pcc_doc_edge(c, @"margin", @"top", box.size.width),
            bottom = pcc_doc_edge(c, @"margin", @"bottom", box.size.width);
    CGFloat w = pcc_doc_length(c.style[@"width"], box.size.width, c.fontSize,
                               box.size.width),
            h = pcc_doc_length(c.style[@"height"], box.size.height, c.fontSize,
                               natural.height);
    if ([c.source[@"tag"] isEqual:@"html"] ||
        [c.source[@"tag"] isEqual:@"body"])
      h = box.size.height;
    w = MIN(w, pcc_doc_length(c.style[@"max-width"], box.size.width, c.fontSize, CGFLOAT_MAX));
    pcc_doc_layout(c, NSMakeRect(box.origin.x, y + top, w, h));
    y += top + h + bottom;
  }
}
// Overflow contributes to the closest ancestor that clips the axis. Measure
// in the unscrolled coordinate space, including intrinsic text line breaks.
static BOOL pcc_doc_clips(PCCDocumentNode *node, BOOL horizontal) {
  NSString *value = node.style[horizontal ? @"overflow-x" : @"overflow-y"];
  NSString *other = node.style[horizontal ? @"overflow-y" : @"overflow-x"];
  if (!value || [value isEqual:@"visible"])
    return other && ![other isEqual:@"visible"] && ![other isEqual:@"clip"];
  return [@[@"scroll", @"auto", @"hidden", @"clip", @"overlay"] containsObject:value];
}
static NSSize pcc_doc_scroll_area(PCCDocumentNode *node) {
  NSRect frame = node.frame;
  CGFloat border = pcc_doc_border(node, frame.size.width);
  CGFloat width = MAX(0, frame.size.width - 2 * border - pcc_doc_gutters(node, frame.size.width));
  CGFloat height = MAX(0, frame.size.height - 2 * border);
  CGFloat lastX = 0, lastY = 0;
  if (pcc_doc_textbox(node)) {
    NSRect inner = pcc_doc_inner(node);
    NSMutableAttributedString *text = [[NSMutableAttributedString alloc] initWithString:@""];
    pcc_doc_runs(node, text);
    NSArray<NSValue *> *lines = pcc_doc_lines(node, text, inner.size.width);
    CGFloat natural = 0;
    for (NSValue *part in lines)
      natural = MAX(natural, [text attributedSubstringFromRange:part.rangeValue].size.width);
    lastX = NSMinX(inner) + natural;
    lastY = NSMinY(inner) + node.lineHeight * lines.count;
  } else {
    for (PCCDocumentNode *child in node.children) {
      if (child.hidden || !child.hasLayout || pcc_doc_fully_clipped(child) ||
          [child.style[@"position"] isEqual:@"fixed"]) continue;
      NSRect r = child.frame;
      lastX = MAX(lastX, NSMaxX(r));
      lastY = MAX(lastY, NSMaxY(r));
      BOOL x = !pcc_doc_clips(child, YES), y = !pcc_doc_clips(child, NO);
      if ((x || y) && child.children.count) {
        NSSize area = pcc_doc_scroll_area(child);
        if (x) lastX = MAX(lastX, NSMinX(r) + area.width);
        if (y) lastY = MAX(lastY, NSMinY(r) + area.height);
      }
    }
  }
  if (lastX != 0)
    width = MAX(width, lastX + node.scroll.x - NSMinX(frame) +
                pcc_doc_edge(node, @"padding", @"right", frame.size.width) - border -
                pcc_doc_leading_gutter(node, frame.size.width));
  if (lastY != 0)
    height = MAX(height, lastY + node.scroll.y - NSMinY(frame) +
                 pcc_doc_edge(node, @"padding", @"bottom", frame.size.width) - border);
  return NSMakeSize(width, height);
}
static BOOL pcc_doc_scroll(PCCDocumentNode *node, NSPoint requested, double *result) {
  if (node.hidden || !node.hasLayout || [node.style[@"display"] isEqual:@"contents"]) {
    if (result) for (NSUInteger i = 0; i < 4; ++i) result[i] = 0;
    return NO;
  }
  NSSize area = pcc_doc_scroll_area(node);
  CGFloat border = pcc_doc_border(node, node.frame.size.width);
  NSPoint next = NSZeroPoint;
  if (pcc_doc_clips(node, YES) && ![node.style[@"overflow-x"] isEqual:@"clip"])
    next.x = MAX(0, MIN(requested.x, area.width - node.frame.size.width + 2 * border +
                        pcc_doc_gutters(node, node.frame.size.width)));
  if (pcc_doc_clips(node, NO) && ![node.style[@"overflow-y"] isEqual:@"clip"])
    next.y = MAX(0, MIN(requested.y, area.height - node.frame.size.height + 2 * border));
  if (result) {
    result[0] = area.width; result[1] = area.height;
    result[2] = next.x; result[3] = next.y;
  }
  if (NSEqualPoints(next, node.scroll)) return NO;
  node.scroll = next;
  node.hasLayout = NO;
  pcc_doc_layout(node, node.layoutFrame);
  return YES;
}
static NSDictionary *pcc_doc_inherited(PCCDocumentNode *parent) {
  if (!parent) return @{};
  if (!parent.inherited) {
    NSMutableDictionary *result = [NSMutableDictionary dictionary];
    NSArray *properties = @[
      @"font-size", @"font-family", @"font-weight", @"font-style",
      @"line-height", @"color", @"text-align", @"white-space",
      @"word-break", @"overflow-wrap", @"visibility", @"caret-color"
    ];
    for (NSString *key in parent.style)
      if ([key hasPrefix:@"--"] || [properties containsObject:key])
        result[key] = parent.style[key];
    parent.inherited = result;
  }
  return parent.inherited;
}
static NSDictionary *pcc_doc_cascade(PCCDocumentNode *n, PCCDocumentNode *parent) {
  NSArray *original = n.source[@"styles"];
  NSDictionary *inherited = pcc_doc_inherited(parent);
  if (!original.count) {
    n.inherited = inherited;
    return inherited;
  }
  NSMutableDictionary *style = [inherited mutableCopy];
  NSMutableArray<NSNumber *> *indices = [NSMutableArray array];
  for (NSUInteger i = 0; i < original.count; i++)
    [indices addObject:@(i)];
  [indices
      sortUsingComparator:^NSComparisonResult(NSNumber *left, NSNumber *right) {
        NSDictionary *a = original[left.unsignedIntegerValue],
                     *b = original[right.unsignedIntegerValue];
        for (NSString *key in @[ @"important", @"ids", @"classes", @"types" ]) {
          NSInteger x = [a[key] integerValue], y = [b[key] integerValue];
          if (x != y)
            return x < y ? NSOrderedAscending : NSOrderedDescending;
        }
        return [left compare:right];
      }];
  NSMutableArray *rows = [NSMutableArray array];
  for (NSNumber *index in indices)
    [rows addObject:original[index.unsignedIntegerValue]];
  for (NSDictionary *row in rows)
    if (!row[@"pseudo"] && [row[@"name"] hasPrefix:@"--"])
      style[row[@"name"]] = row[@"value"];
  for (NSDictionary *row in rows) {
    NSString *name = row[@"name"];
    if ([name hasPrefix:@"--"]) continue;
    NSString *value = pcc_doc_resolve(row[@"value"], style, 0);
    if (row[@"pseudo"]) {
      if ([row[@"pseudo"] isEqual:@"::-webkit-scrollbar"] &&
          ([name isEqual:@"width"] || [name isEqual:@"display"]))
        style[[@"::-webkit-scrollbar/" stringByAppendingString:name]] = value;
      if ([row[@"pseudo"] isEqual:@"::placeholder"] &&
          ([name isEqual:@"color"] || [name isEqual:@"opacity"]))
        style[[@"::placeholder/" stringByAppendingString:name]] = value;
      continue;
    }
    if ([name isEqual:@"overflow"]) {
      NSArray<NSString *> *axes = pcc_doc_words(value);
      if (axes.count == 1 || axes.count == 2) {
        style[@"overflow-x"] = axes.firstObject;
        style[@"overflow-y"] = axes.lastObject;
      }
      continue;
    }
    if ([name isEqual:@"place-items"]) {
      NSArray<NSString *> *axes = pcc_doc_words(value);
      if ([value isEqual:@"inherit"]) {
        style[@"align-items"] = parent.style[@"align-items"];
        style[@"justify-items"] = parent.style[@"justify-items"];
      } else if (axes.count == 1 || axes.count == 2) {
        style[@"align-items"] = axes.firstObject;
        style[@"justify-items"] = axes.lastObject;
      }
      continue;
    }
    if ([name isEqual:@"caret-color"] && [value isEqual:@"unset"]) value = @"inherit";
    if ([name isEqual:@"letter-spacing"] &&
        ([value isEqual:@"inherit"] || [value isEqual:@"unset"])) {
      [style removeObjectForKey:name];
      continue;
    }
    // A background shorthand resets the earlier color longhand, including
    // when its own color is transparent or omitted. A later longhand wins.
    if ([name isEqual:@"background"]) {
      [style removeObjectForKey:@"background-color"];
      if ([value isEqual:@"inherit"])
        value = parent.style[@"background-color"] ?: parent.style[@"background"] ?: @"transparent";
    }
    if ([name isEqual:@"visibility"]) {
      if ([value isEqual:@"initial"]) value = @"visible";
      if ([value isEqual:@"unset"]) value = @"inherit";
    }
    if ([value isEqual:@"inherit"]) {
      if (parent.style[name])
        style[name] = parent.style[name];
      continue;
    }
    style[name] = value;
    if ([name isEqual:@"padding"] || [name isEqual:@"margin"] || [name isEqual:@"inset"]) {
      NSArray *v = pcc_doc_words(value);
      if (v.count && v.count <= 4) {
        NSArray *sides = @[ @"top", @"right", @"bottom", @"left" ];
        NSUInteger indices[4] = {0, v.count > 1 ? 1 : 0, v.count > 2 ? 2 : 0,
                                 v.count > 3   ? 3
                                 : v.count > 1 ? 1
                                               : 0};
        for (int j = 0; j < 4; j++)
          style[[name isEqual:@"inset"] ? sides[j] :
                 [NSString stringWithFormat:@"%@-%@", name, sides[j]]] = v[indices[j]];
      }
    }
    if ([name isEqual:@"border"]) {
      NSArray *v = pcc_doc_words(value);
      if (v.count > 0)
        style[@"border-width"] = v[0];
      if (v.count > 1)
        style[@"border-style"] = v[1];
      if (v.count > 2)
        style[@"border-color"] = v[2];
    }
  }
  return style;
}
// CSS on an outer SVG scales its painted viewport, including an expanded
// local symbol. Keep that mapping separate from SVG transform attributes
// and the intrinsic dimensions supplied to the layout algorithm.
static BOOL pcc_doc_scale_factor(NSString *value, CGFloat *result) {
  NSScanner *scan = [NSScanner scannerWithString:pcc_doc_trim(value)];
  double parsed;
  if (![scan scanDouble:&parsed] || !isfinite(parsed)) return NO;
  if ([scan scanString:@"%" intoString:nil]) parsed /= 100;
  if (!scan.isAtEnd) return NO;
  *result = parsed;
  return YES;
}
static BOOL pcc_doc_svg_scale(NSString *source, NSSize *mapping) {
  *mapping = NSMakeSize(1, 1);
  if (!source.length || [source isEqual:@"none"]) return YES;
  CGFloat x = 1, y = 1;
  for (NSString *part in pcc_doc_words(source.lowercaseString)) {
    NSRange start = [part rangeOfString:@"("];
    if (start.location == NSNotFound || ![part hasSuffix:@")"]) return NO;
    NSString *name = [part substringToIndex:start.location];
    NSArray<NSString *> *args = [[part substringWithRange:
      NSMakeRange(start.location + 1, part.length - start.location - 2)] componentsSeparatedByString:@","];
    CGFloat a, b;
    if (!pcc_doc_scale_factor(args[0], &a)) return NO;
    if ([name isEqual:@"scale"] && args.count <= 2) {
      b = a;
      if (args.count == 2 && !pcc_doc_scale_factor(args[1], &b)) return NO;
      x *= a;
      y *= b;
    } else if ([name isEqual:@"scalex"] && args.count == 1) x *= a;
    else if ([name isEqual:@"scaley"] && args.count == 1) y *= a;
    else return NO;
    if (!isfinite(x) || !isfinite(y)) return NO;
  }
  *mapping = NSMakeSize(x, y);
  return YES;
}
static CGFloat pcc_doc_origin(NSString *value, CGFloat basis, CGFloat font) {
  if (!value.length || [value isEqual:@"center"]) return basis / 2;
  if ([value isEqual:@"left"] || [value isEqual:@"top"]) return 0;
  if ([value isEqual:@"right"] || [value isEqual:@"bottom"]) return basis;
  return pcc_doc_length(value, basis, font, basis / 2);
}
static CGAffineTransform pcc_doc_svg_transform(PCCDocumentNode *node) {
  NSSize scale = node.svgScale;
  if (!node.svgTransformKnown || (scale.width == 1 && scale.height == 1))
    return CGAffineTransformIdentity;
  NSArray<NSString *> *origin = pcc_doc_words(node.style[@"transform-origin"] ?: @"center");
  NSString *x = origin.firstObject, *y = origin.count > 1 ? origin[1] : nil;
  if ([x isEqual:@"top"] || [x isEqual:@"bottom"] || [y isEqual:@"left"] || [y isEqual:@"right"]) {
    NSString *swap = x;
    x = y;
    y = swap;
  }
  NSRect frame = node.frame;
  CGFloat tx = NSMinX(frame) + pcc_doc_origin(x, NSWidth(frame), node.fontSize);
  CGFloat ty = NSMinY(frame) + pcc_doc_origin(y, NSHeight(frame), node.fontSize);
  return CGAffineTransformMake(scale.width, 0, 0, scale.height,
                                tx * (1 - scale.width), ty * (1 - scale.height));
}
static CGFloat pcc_doc_vector_edge(CGFloat position, CGFloat scale) {
  // Snap to a whole device pixel after quantizing the layout coordinate.
  return round(round(position * scale * 64) / 64) / scale;
}
static NSRect pcc_doc_painted_frame(PCCDocumentNode *node) {
  if (!node.svgTransformKnown) return node.frame;
  return CGRectApplyAffineTransform(node.frame, pcc_doc_svg_transform(node));
}
static void pcc_doc_styles(PCCDocumentNode *n, PCCDocumentNode *parent,
                           NSUInteger depth, NSArray<PCCDocumentNode *> *previous) {
  if (depth > 128) {
    n.hidden = YES;
    return;
  }
  // Only declarations and the DOM parent's complete cascade enter the
  // computation. Explicit inherit may depend on non-inherited properties.
  // Layout and visibility are recomputed on every commit, even on a hit.
  NSUInteger i = [n.source[@"index"] unsignedIntegerValue];
  PCCDocumentNode *old = i < previous.count ? previous[i] : nil;
  NSUInteger p = [parent.source[@"index"] unsignedIntegerValue];
  if (old.style && (!parent || (p < previous.count &&
      [old.source[@"parent"] isEqual:parent.source[@"index"]] &&
      previous[p].style == parent.style)) &&
      [old.source[@"styles"] isEqual:n.source[@"styles"]]) {
    n.style = old.style;
    n.inherited = old.inherited;
  } else {
    n.style = pcc_doc_cascade(n, parent);
  }
  NSDictionary *style = n.style;
  NSString *tag = n.source[@"tag"];
  if ([tag isEqual:@"svg"]) {
    NSSize mapping;
    n.svgTransformKnown = pcc_doc_svg_scale(style[@"transform"], &mapping);
    n.svgScale = mapping;
  }
  n.invisible = [style[@"visibility"] isEqual:@"hidden"] || [style[@"visibility"] isEqual:@"collapse"];
  n.hidden = parent.hidden || [style[@"display"] isEqual:@"none"] ||
             (n.source[@"attributes"][@"hidden"] && !style[@"display"]) ||
             [@[ @"head", @"script", @"style", @"link", @"meta", @"title" ]
                 containsObject:tag];
  n.fontSize = pcc_doc_length(
      style[@"font-size"], parent ? parent.fontSize : 16,
      parent ? parent.fontSize : 16, parent ? parent.fontSize : 16);
  // The inherited value of an em length is the parent's computed length.
  n.letterSpacing = style[@"letter-spacing"]
      ? pcc_doc_length(style[@"letter-spacing"], n.fontSize, n.fontSize, 0)
      : parent.letterSpacing;
  n.lineHeight = pcc_doc_length(style[@"line-height"], n.fontSize, n.fontSize,
                                parent ? parent.lineHeight : n.fontSize * 1.2);
  if (style[@"font-size"] && !style[@"line-height"])
    n.lineHeight = n.fontSize * 1.2;
  CGFloat alpha = pcc_doc_length(style[@"opacity"], 1, n.fontSize, 1);
  n.ownOpacity = MIN(1, MAX(0, alpha));
  n.opacity = (parent ? parent.opacity : 1) * n.ownOpacity;
  // Inherit through the DOM parent before constructing the box tree.
  // A display:contents node retains its identity but supplies no box.
  NSMutableArray<PCCDocumentNode *> *boxes = [NSMutableArray array];
  for (PCCDocumentNode *c in n.children) {
    pcc_doc_styles(c, n, depth + 1, previous);
    if (!c.hidden && [c.style[@"display"] isEqual:@"contents"])
      [boxes addObjectsFromArray:c.children];
    else
      [boxes addObject:c];
  }
  n.children = boxes;
  for (PCCDocumentNode *child in boxes) child.container = n;
}
// Serialize geometric elements only. Local use references expand to the
// matching symbol without passing URLs or arbitrary markup to the decoder.
// A uniform viewport transform changes path geometry, but an explicitly
// non-scaling stroke stays in CSS pixels. For non-uniform scales or nested
// transform attributes, a scalar width cannot represent the full mapping.
static CGFloat pcc_doc_viewbox_scale(PCCDocumentNode *box, PCCDocumentNode *source) {
  if (!box.svgTransformKnown || fabs(box.svgScale.width) != fabs(box.svgScale.height)) return NAN;
  CGFloat scale = fabs(box.svgScale.width);
  NSString *value = source.source[@"attributes"][@"viewBox"];
  if (!value.length) return scale;
  NSArray *parts = pcc_doc_words([value stringByReplacingOccurrencesOfString:@"," withString:@" "]);
  if (parts.count != 4) return NAN;
  CGFloat w = [parts[2] doubleValue], h = [parts[3] doubleValue];
  if (!(w > 0 && h > 0)) return NAN;
  CGFloat x = box.frame.size.width / w, y = box.frame.size.height / h;
  NSString *aspect = source.source[@"attributes"][@"preserveAspectRatio"];
  if ([aspect hasPrefix:@"none"] && x != y) return NAN;
  return scale * ([aspect containsString:@"slice"] ? MAX(x, y) : MIN(x, y));
}
static NSXMLElement *pcc_doc_vector_element(PCCDocumentNode *n, NSString *tag,
                                             NSString *color, NSUInteger depth,
                                             CGFloat scale, CGFloat strokeWidth) {
  if (depth > 32) return nil;
  NSDictionary *attributes = n.source[@"attributes"];
  if (attributes[@"transform"]) scale = NAN;
  NSString *stroke = attributes[@"stroke-width"];
  if (stroke) {
    NSScanner *scan = [NSScanner scannerWithString:stroke];
    double v;
    BOOL numeric = [scan scanDouble:&v];
    [scan scanString:@"px" intoString:nil];
    strokeWidth = numeric && scan.isAtEnd && v >= 0 ? v : NAN;
  }
  BOOL fixed = scale > 0 && isfinite(strokeWidth / scale) &&
      [attributes[@"vector-effect"] isEqual:@"non-scaling-stroke"];
  NSXMLElement *element = [[NSXMLElement alloc] initWithName:tag];
  if (fixed)
    [element addAttribute:[NSXMLNode attributeWithName:@"stroke-width"
                                          stringValue:@(strokeWidth / scale).stringValue]];
  for (NSString *key in @[@"viewBox", @"preserveAspectRatio", @"width", @"height", @"d", @"x", @"y",
                          @"x1", @"y1", @"x2", @"y2", @"cx", @"cy", @"r",
                          @"rx", @"ry", @"points", @"fill", @"stroke", @"opacity",
                          @"fill-rule", @"stroke-width", @"stroke-linecap",
                          @"stroke-linejoin", @"vector-effect", @"transform"]) {
    if (fixed && ([key isEqual:@"stroke-width"] || [key isEqual:@"vector-effect"])) continue;
    NSString *value = attributes[key];
    if (!value) continue;
    if ([value isEqual:@"currentColor"]) value = color;
    if ([key isEqual:@"fill"] || [key isEqual:@"stroke"]) {
      if (![value isEqual:@"none"] && ![value isEqual:@"black"] &&
          ![value isEqual:@"white"] && ![value hasPrefix:@"#"]) return nil;
    }
    [element addAttribute:[NSXMLNode attributeWithName:key stringValue:value]];
  }
  for (PCCDocumentNode *child in n.children) {
    NSString *name = child.source[@"tag"];
    if (![@[@"g", @"path", @"rect", @"circle", @"ellipse", @"line", @"polygon",
            @"polyline"] containsObject:name]) continue;
    NSXMLElement *part = pcc_doc_vector_element(child, name, color, depth+1, scale, strokeWidth);
    if (!part) return nil;
    [element addChild:part];
  }
  return element;
}
static void pcc_doc_vectors(NSArray<PCCDocumentNode *> *nodes,
                            NSArray<PCCDocumentNode *> *previous) {
  NSMutableDictionary *symbols = [NSMutableDictionary dictionary];
  for (PCCDocumentNode *n in nodes) {
    NSString *key = n.source[@"attributes"][@"id"];
    if ([n.source[@"tag"] isEqual:@"symbol"] && key.length && !symbols[key]) symbols[key] = n;
  }
  for (PCCDocumentNode *n in nodes) {
    if (![n.source[@"tag"] isEqual:@"svg"] || n.hidden || NSIsEmptyRect(n.frame) ||
        !isfinite(n.frame.size.width) || !isfinite(n.frame.size.height) ||
        n.frame.size.width > 8192 || n.frame.size.height > 8192) continue;
    NSColor *ink = [pcc_doc_color(n.style[@"color"] ?: @"black")
        colorUsingColorSpace:NSColorSpace.sRGBColorSpace];
    NSString *color = [NSString stringWithFormat:@"#%02x%02x%02x",
         (unsigned)round(ink.redComponent * 255), (unsigned)round(ink.greenComponent * 255),
         (unsigned)round(ink.blueComponent * 255)];
    PCCDocumentNode *source = n;
    if (n.children.count == 1 && [n.children.firstObject.source[@"tag"] isEqual:@"use"]) {
      NSString *href = n.children.firstObject.source[@"attributes"][@"href"];
      if (![href hasPrefix:@"#"] || href.length < 2) continue;
      source = symbols[[href substringFromIndex:1]];
      if (!source) continue;
    }
    NSXMLElement *svg = pcc_doc_vector_element(source, @"svg", color, 0,
                                                 pcc_doc_viewbox_scale(n, source), 1);
    if (!svg || !svg.childCount) continue;
    [svg addAttribute:[NSXMLNode attributeWithName:@"xmlns" stringValue:@"http://www.w3.org/2000/svg"]];
    [svg removeAttributeForName:@"width"];
    [svg removeAttributeForName:@"height"];
    [svg addAttribute:[NSXMLNode attributeWithName:@"width" stringValue:@(n.frame.size.width).stringValue]];
    [svg addAttribute:[NSXMLNode attributeWithName:@"height" stringValue:@(n.frame.size.height).stringValue]];
    NSData *data = [svg.XMLString dataUsingEncoding:NSUTF8StringEncoding];
    if (data.length <= 1024 * 1024) {
      // Compare the sanitized, expanded SVG, including inherited ink and
      // resolved size. A changed symbol behind the same href must repaint.
      NSUInteger i = [n.source[@"index"] unsignedIntegerValue];
      PCCDocumentNode *old = i < previous.count ? previous[i] : nil;
      n.vectorSource = data;
      n.vector = old.vector && [data isEqualToData:old.vectorSource]
          ? old.vector : [[NSImage alloc] initWithData:data];
    }
  }
}
static NSData *pcc_doc_hex(NSString *hex) {
  if (![hex isKindOfClass:NSString.class] || hex.length % 2 ||
      hex.length > 32 * 1024 * 1024)
    return nil;
  NSMutableData *data = [NSMutableData dataWithLength:hex.length / 2];
  uint8_t *out = data.mutableBytes;
  for (NSUInteger i = 0; i < data.length; i++) {
    unsigned v = 0;
    if (![[NSScanner
            scannerWithString:[hex substringWithRange:NSMakeRange(i * 2, 2)]]
            scanHexInt:&v])
      return nil;
    out[i] = (uint8_t)v;
  }
  return data;
}
// Split shadow layers outside CSS color functions. The first layer is
// closest to the viewer. Outer shadows never cover the box interior.
// CSS superellipse(k) has Lamé exponent 2^k. Resolve the shape once for
// fill, clipping, stroke and each outset shadow. Fully round ends use the
// familiar circular path even when the theme uses smoother panel corners.
static CGFloat pcc_doc_corner(PCCDocumentNode *n) {
  NSString *value = pcc_doc_trim(n.style[@"corner-shape"] ?: @"round").lowercaseString;
  if ([value isEqual:@"squircle"]) return 2;
  if (![value hasPrefix:@"superellipse("] || ![value hasSuffix:@")"]) return 1;
  NSString *argument = [value substringWithRange:NSMakeRange(13, value.length - 14)];
  NSScanner *scanner = [NSScanner scannerWithString:pcc_doc_trim(argument)];
  double k;
  if (![scanner scanDouble:&k] || !scanner.isAtEnd || !isfinite(k) || k < 0 || k > 8) return 1;
  return k;
}
static NSBezierPath *pcc_doc_shape(PCCDocumentNode *node, NSRect rect, CGFloat radius) {
  if (NSIsEmptyRect(rect)) return [NSBezierPath bezierPath];
  CGFloat r = MAX(0, MIN(radius, MIN(NSWidth(rect), NSHeight(rect)) / 2));
  if (!r) return [NSBezierPath bezierPathWithRect:rect];
  CGFloat k = pcc_doc_corner(node);
  if (k == 1) return [NSBezierPath bezierPathWithRoundedRect:rect xRadius:r yRadius:r];
  CGFloat power = exp2(1 - k);
  NSUInteger steps = (NSUInteger)MIN(96, MAX(12, ceil(sqrt(r) * 4)));
  NSBezierPath *result = [NSBezierPath bezierPath];
  NSPoint centers[] = {
    {NSMaxX(rect)-r, NSMinY(rect)+r}, {NSMaxX(rect)-r, NSMaxY(rect)-r},
    {NSMinX(rect)+r, NSMaxY(rect)-r}, {NSMinX(rect)+r, NSMinY(rect)+r}
  };
  for (int q = 0; q < 4; ++q) {
    for (NSUInteger j = 0; j <= steps; ++j) {
      CGFloat angle = M_PI_2 * j / steps;
      CGFloat a = j == steps ? 0 : r * pow(cos(angle), power);
      CGFloat b = j == 0 ? 0 : r * pow(sin(angle), power);
      NSPoint p = centers[q];
      p.x += q == 0 ? b : q == 1 ? a : q == 2 ? -b : -a;
      p.y += q == 0 ? -a : q == 1 ? b : q == 2 ? a : -b;
      if (!q && !j) [result moveToPoint:p];
      else [result lineToPoint:p];
    }
  }
  [result closePath];
  return result;
}
static void pcc_doc_outer_shadows(PCCDocumentNode *node, NSBezierPath *shape, CGFloat radius) {
  NSString *source = node.style[@"box-shadow"];
  if (!source.length || [source isEqual:@"none"] || node.opacity <= 0) return;
  NSMutableArray<NSString *> *layers = [NSMutableArray array];
  NSInteger level = 0;
  NSUInteger start = 0;
  for (NSUInteger i = 0; i <= source.length; i++) {
    unichar c = i == source.length ? ',' : [source characterAtIndex:i];
    if (c == '(') level++;
    if (c == ')') level--;
    if (c == ',' && !level) {
      [layers addObject:[source substringWithRange:NSMakeRange(start, i - start)]];
      start = i + 1;
    }
  }
  for (NSString *layer in layers.reverseObjectEnumerator) {
    CGFloat lengths[4] = {0};
    NSUInteger count = 0;
    NSString *color = nil;
    BOOL valid = YES;
    for (NSString *token in pcc_doc_words(layer)) {
      CGFloat size = pcc_doc_length(token, 0, node.fontSize, NAN);
      if (isfinite(size) && count < 4) lengths[count++] = size;
      else if (!color && ![token isEqual:@"inset"] && isnan(size)) color = token;
      else { valid = NO; break; }
    }
    if (!valid || count < 2 || lengths[2] < 0) continue;
    CGFloat blur = lengths[2], spread = lengths[3];
    NSColor *ink = pcc_doc_color(color ?: node.style[@"color"] ?: @"black");
    if (!ink.alphaComponent) continue;
    NSRect outer = NSOffsetRect(NSInsetRect(node.frame, -spread, -spread), lengths[0], lengths[1]);
    if (NSIsEmptyRect(outer)) continue;
    [NSGraphicsContext saveGraphicsState];
    NSRect bounds = NSInsetRect(NSUnionRect(node.frame, outer), -2 * blur - 1, -2 * blur - 1);
    NSBezierPath *outside = [NSBezierPath bezierPathWithRect:bounds];
    outside.windingRule = NSEvenOddWindingRule;
    [outside appendBezierPath:shape];
    [outside addClip];
    if (blur > 0) {
      // Translate the source beyond the clip. Only its shadow reaches the
      // canvas. A horizontal offset works for both flipped and normal views.
      CGFloat shift = bounds.size.width + 1;
      NSShadow *shadow = [NSShadow new];
      shadow.shadowColor = ink;
      shadow.shadowOffset = NSMakeSize(-shift, 0);
      shadow.shadowBlurRadius = blur / 2;
      [shadow set];
      outer.origin.x += shift;
      [NSColor.blackColor setFill];
    } else {
      [ink setFill];
    }
    CGFloat corner = radius > 0 ? MAX(0, radius + spread) : 0;
    [pcc_doc_shape(node, outer, corner) fill];
    [NSGraphicsContext restoreGraphicsState];
  }
}
// Quantize font ascent and descent before splitting the line's leading.
// The extra device pixel of an odd split belongs below the run.
typedef struct { CGFloat top, baseline, height; } PCCDocumentLine;
static PCCDocumentLine pcc_doc_line_metrics(CGFloat y, CGFloat lineHeight, CGFloat scale,
                                            CGFloat ascent, CGFloat descent) {
  scale = MAX(1, scale);
  CGFloat up = round(ascent * scale), down = round(descent * scale);
  CGFloat top = y + floor((lineHeight * scale - up - down) / 2) / scale;
  return (PCCDocumentLine){top, top + up / scale, (up + down) / scale};
}
static void pcc_doc_text_sampling(CGContextRef context) {
  // Use grayscale antialiasing without AppKit's stem darkening.
  CGContextSetAllowsFontSmoothing(context, false);
  CGContextSetShouldSmoothFonts(context, false);
  CGContextSetAllowsFontSubpixelPositioning(context, true);
  CGContextSetShouldSubpixelPositionFonts(context, true);
  CGContextSetAllowsFontSubpixelQuantization(context, false);
  CGContextSetShouldSubpixelQuantizeFonts(context, false);
}
// HTML propagates the root background, or the body background when the
// root is transparent, to the canvas. Opaque documents can paint directly
// into the display profile. Preserve uncomposited alpha in sRGB for surfaces
// which must be blended with a separate native backdrop.
static BOOL pcc_doc_alpha_canvas(PCCDocumentNode *document) {
  for (PCCDocumentNode *html in document.children) {
    if (html.hidden || ![html.source[@"tag"] isEqual:@"html"]) continue;
    NSColor *root = pcc_doc_color(html.style[@"background-color"] ?: html.style[@"background"]);
    if (root.alphaComponent > 0) return root.alphaComponent * html.opacity < 1;
    for (PCCDocumentNode *body in html.children) {
      if (body.hidden || ![body.source[@"tag"] isEqual:@"body"]) continue;
      NSColor *color = pcc_doc_color(body.style[@"background-color"] ?: body.style[@"background"]);
      return color.alphaComponent * body.opacity < 1;
    }
  }
  return YES;
}
// Core Text shapes the complete line and supplies the selected fonts and
// glyph advances. Snap the line origin to the layout grid (1/64 of a device
// pixel), then rasterize each absolute horizontal position on the quarter
// pixel grid. Rounding advances would accumulate drift across a long line.
// Preserve native shaping, fallback and line breaks across fixed-size batches.
static void pcc_doc_draw_line(CTLineRef line, CGContextRef context, CGFloat origin,
                              CGFloat baseline, CGFloat scale) {
  const CGFloat units = 64 * MAX(1, scale);
  const CGFloat x = round(origin * units) / units;
  const CGFloat grid = 4 * MAX(1, scale);
  CGContextTranslateCTM(context, 0, baseline);
  CGContextScaleCTM(context, 1, -1);
  CGContextSetTextMatrix(context, CGAffineTransformIdentity);
  CGGlyph glyphs[128];
  CGPoint positions[128];
  for (id item in (__bridge NSArray *)CTLineGetGlyphRuns(line)) {
    CTRunRef run = (__bridge CTRunRef)item;
    NSDictionary *attrs = (__bridge NSDictionary *)CTRunGetAttributes(run);
    CTFontRef font = (__bridge CTFontRef)attrs[NSFontAttributeName];
    NSColor *ink = attrs[NSForegroundColorAttributeName];
    if (!font || ![ink isKindOfClass:NSColor.class] || (CTRunGetStatus(run) & kCTRunStatusHasNonIdentityMatrix)) {
      CGContextSetTextPosition(context, x, 0);
      CTRunDraw(run, context, CFRangeMake(0, 0));
      continue;
    }
    CGContextSetFillColorWithColor(context, ink.CGColor);
    const CFIndex length = CTRunGetGlyphCount(run);
    for (CFIndex first = 0; first < length; first += 128) {
      CFIndex count = MIN(128, length - first);
      CFRange range = CFRangeMake(first, count);
      CTRunGetPositions(run, range, positions);
      CTRunGetGlyphs(run, range, glyphs);
      for (CFIndex k = 0; k < count; ++k)
        positions[k].x = round((x + positions[k].x) * grid) / grid;
      CTFontDrawGlyphs(font, glyphs, positions, count, context);
    }
  }
}
static void pcc_doc_draw(PCCDocumentNode *n, NSDictionary *images, CGFloat scale) {
  if (n.hidden || n.opacity <= 0 || pcc_doc_fully_clipped(n) || NSIsEmptyRect(n.frame))
    return;
  if (n.svgTransformKnown && (!n.svgScale.width || !n.svgScale.height)) return;
  [NSGraphicsContext saveGraphicsState];
  // Composite the element together with all its descendants. Blending
  // each paint independently would tint a white icon with its own backdrop.
  CGContextRef group = NSGraphicsContext.currentContext.CGContext;
  if (n.svgTransformKnown) CGContextConcatCTM(group, pcc_doc_svg_transform(n));
  if (n.ownOpacity < 1) {
    CGContextSetAlpha(group, n.ownOpacity);
    CGContextBeginTransparencyLayer(group, NULL);
  }
  CGFloat radius = pcc_doc_radius(n);
  NSBezierPath *shape = pcc_doc_shape(n, n.frame, radius);
  if (!n.invisible) pcc_doc_outer_shadows(n, shape, radius);
  NSColor *background =
      pcc_doc_color(n.style[@"background-color"] ?: n.style[@"background"]);
  // A transparent source-over fill still rasterizes its entire path on
  // extended-range displays. Only the paint is empty. Preserve the shape
  // for shadows and clipping, the border width and all descendant paint.
  if (!n.invisible && background.alphaComponent > 0) {
    [background setFill];
    [shape fill];
  }
  CGFloat border = pcc_doc_border(n, n.frame.size.width);
  if (border > 0 && !n.invisible) {
    NSColor *color = pcc_doc_color(n.style[@"border-color"] ?: @"transparent");
    if (color.alphaComponent > 0) {
      [color setStroke];
      NSBezierPath *line = pcc_doc_shape(n, NSInsetRect(n.frame, border / 2, border / 2),
                                         MAX(0, radius - border / 2));
      line.lineWidth = border;
      [line stroke];
    }
  }
  if (pcc_doc_clips(n, YES) || pcc_doc_clips(n, NO))
    [shape addClip];
  if ([n.source[@"tag"] isEqual:@"svg"]) {
    if (!n.invisible) {
      // A fractional destination would filter an already rasterized vector
      // a second time. Align painted edges in device space after reflection,
      // keeping the layout frame and the transform origin unchanged.
      NSRect paint = pcc_doc_painted_frame(n);
      CGFloat left = pcc_doc_vector_edge(NSMinX(paint), scale);
      CGFloat top = pcc_doc_vector_edge(NSMinY(paint), scale);
      NSRect aligned = NSMakeRect(left, top,
          pcc_doc_vector_edge(NSMaxX(paint), scale) - left,
          pcc_doc_vector_edge(NSMaxY(paint), scale) - top);
      NSRect dest = CGRectApplyAffineTransform(aligned, CGAffineTransformInvert(pcc_doc_svg_transform(n)));
      if (!NSIsEmptyRect(dest))
        [n.vector drawInRect:dest fromRect:NSZeroRect operation:NSCompositingOperationSourceOver
                    fraction:1 respectFlipped:YES hints:nil];
    }
  } else if ([n.source[@"tag"] isEqual:@"img"]) {
    PCCDocumentImage *asset = images[n.source[@"attributes"][@"src"]];
    NSImage *image = asset.image;
    if (image && !n.invisible) {
      NSRect rect = n.frame;
      if (asset.aspect && ![asset.aspect isEqual:@"none"]) {
        CGFloat sx = rect.size.width / image.size.width,
                sy = rect.size.height / image.size.height,
                scale = [asset.aspect containsString:@"slice"] ? MAX(sx, sy)
                                                               : MIN(sx, sy);
        NSSize size =
            NSMakeSize(image.size.width * scale, image.size.height * scale);
        CGFloat x = [asset.aspect containsString:@"xMin"] ? 0
                    : [asset.aspect containsString:@"xMax"]
                        ? rect.size.width - size.width
                        : (rect.size.width - size.width) / 2;
        CGFloat y = [asset.aspect containsString:@"YMin"] ? 0
                    : [asset.aspect containsString:@"YMax"]
                        ? rect.size.height - size.height
                        : (rect.size.height - size.height) / 2;
        NSRectClip(rect);
        rect = NSMakeRect(rect.origin.x + x, rect.origin.y + y, size.width,
                          size.height);
      }
      [image drawInRect:rect
                fromRect:NSZeroRect
               operation:NSCompositingOperationSourceOver
                fraction:1
          respectFlipped:YES
                   hints:nil];
    }
  } else if ([n.source[@"tag"] isEqual:@"input"] &&
             !n.hasEditor && ![n.source[@"attributes"][@"value"] length]) {
    NSString *placeholder = n.source[@"attributes"][@"placeholder"];
    if ([placeholder isKindOfClass:NSString.class] && placeholder.length) {
      NSRect box = pcc_doc_inner(n);
      NSDictionary *attributes = pcc_doc_placeholder_attributes(n);
      NSRectClip(box);
      CGFloat height = [placeholder sizeWithAttributes:attributes].height;
      [placeholder drawAtPoint:NSMakePoint(NSMinX(box), NSMidY(box) - height / 2)
                withAttributes:attributes];
    }
  } else if (pcc_doc_textbox(n)) {
    NSMutableAttributedString *text =
        [[NSMutableAttributedString alloc] initWithString:@""];
    pcc_doc_runs(n, text);
    if (text.length) {
      NSRect box = pcc_doc_inner(n);
      BOOL centered = [n.style[@"text-align"] isEqual:@"center"] ||
                      [n.style[@"justify-content"] isEqual:@"center"];
      NSArray<NSValue *> *lines = pcc_doc_lines(n, text, box.size.width);
      CGFloat lineY = box.origin.y;
      if ([n.style[@"align-items"] isEqual:@"center"])
        lineY += (box.size.height - n.lineHeight * lines.count) / 2;
      for (NSValue *part in lines) {
        NSAttributedString *fragment = [text attributedSubstringFromRange:part.rangeValue];
        CTLineRef line = CTLineCreateWithAttributedString(
            (__bridge CFAttributedStringRef)fragment);
        CGFloat ascent = 0, descent = 0, leading = 0;
        double width =
            CTLineGetTypographicBounds(line, &ascent, &descent, &leading);
        CGFloat baseline = pcc_doc_line_metrics(lineY, n.lineHeight, scale, ascent, descent).baseline;
        CGContextRef context = NSGraphicsContext.currentContext.CGContext;
        CGContextSaveGState(context);
        pcc_doc_text_sampling(context);
        pcc_doc_draw_line(line, context,
                          box.origin.x + (centered ? (box.size.width - width) / 2 : 0),
                          baseline, scale);
        CGContextRestoreGState(context);
        CFRelease(line);
        lineY += n.lineHeight;
      }
    }
  } else
    for (PCCDocumentNode *c in n.children)
      pcc_doc_draw(c, images, scale);
  if (n.ownOpacity < 1) CGContextEndTransparencyLayer(group);
  [NSGraphicsContext restoreGraphicsState];
}
// Logical document focus can outlive key-window activation. Only accept a
// connected element or the no-element sentinel from the current frame.
static BOOL pcc_doc_check_focus(NSDictionary *focus, NSArray<PCCDocumentNode *> *nodes, NSSet *connected) {
  if (!focus) return YES;
  if (![focus isKindOfClass:NSDictionary.class] ||
      ![focus[@"active"] isKindOfClass:NSNumber.class] ||
      CFGetTypeID((__bridge CFTypeRef)focus[@"active"]) != CFBooleanGetTypeID()) return NO;
  NSNumber *index = focus[@"node"];
  if (![index isKindOfClass:NSNumber.class] ||
      CFGetTypeID((__bridge CFTypeRef)index) == CFBooleanGetTypeID()) return NO;
  if (index.doubleValue == -1) return YES;
  return index.doubleValue >= 0 && index.doubleValue < nodes.count &&
      index.doubleValue == index.unsignedIntegerValue && [connected containsObject:index] &&
      [nodes[index.unsignedIntegerValue].source[@"tag"] length] > 0;
}
// A producer can attach one collapsed selection to a frame. Validate it
// against the incoming tree before exchanging either the tree or the caret.
// An element offset counts children. A text offset counts UTF-16 units.
static BOOL pcc_doc_check_caret(NSDictionary *caret, NSArray<PCCDocumentNode *> *nodes, NSSet *connected) {
  if (!caret) return YES;
  if (![caret isKindOfClass:NSDictionary.class] ||
      ![caret[@"active"] isKindOfClass:NSNumber.class] ||
      CFGetTypeID((__bridge CFTypeRef)caret[@"active"]) != CFBooleanGetTypeID()) return NO;
  for (NSString *name in @[@"host", @"node", @"offset"]) {
    NSNumber *value = caret[name];
    if (![value isKindOfClass:NSNumber.class] ||
        CFGetTypeID((__bridge CFTypeRef)value) == CFBooleanGetTypeID() ||
        !isfinite(value.doubleValue) || value.doubleValue < 0 || value.doubleValue > UINT32_MAX ||
        value.doubleValue != value.unsignedIntegerValue) return NO;
  }
  if (![connected containsObject:caret[@"host"]] || ![connected containsObject:caret[@"node"]]) return NO;
  NSUInteger host = [caret[@"host"] unsignedIntegerValue], at = [caret[@"node"] unsignedIntegerValue];
  NSString *edit = [nodes[host].source[@"attributes"][@"contenteditable"] lowercaseString];
  if (!edit || ![@[@"", @"true", @"plaintext-only"] containsObject:edit]) return NO;
  NSDictionary *subject = nodes[at].source;
  BOOL text = [subject[@"name"] isEqual:@"#text"];
  if (!text && ![subject[@"tag"] length]) return NO;
  NSUInteger limit = text ? [subject[@"text"] length] : [subject[@"children"] count];
  if ([caret[@"offset"] unsignedIntegerValue] > limit) return NO;
  while (at != host) {
    if (!at || [[nodes[at].source[@"attributes"][@"contenteditable"] lowercaseString] isEqual:@"false"])
      return NO;
    at = [nodes[at].source[@"parent"] unsignedIntegerValue];
  }
  return YES;
}
@implementation PCCDocumentSecureField
- (void)drawRect:(NSRect)dirty {
  CGContextRef context = NSGraphicsContext.currentContext.CGContext;
  CGContextSaveGState(context);
  pcc_doc_text_sampling(context);
  [super drawRect:dirty];
  CGContextRestoreGState(context);
}
@end
@implementation PCCDocumentView
#include "pcc_gui_document_input.inc"
- (void)controlTextDidChange:(NSNotification *)notification {
  if (notification.object == self.password) self.edited = YES;
}
- (void)positionPassword {
  if (!self.password) return;
  PCCDocumentNode *node = self.nodes[self.passwordNode];
  NSRect inner = pcc_doc_inner(node);
  CGFloat height = MIN(node.frame.size.height, self.password.intrinsicContentSize.height);
  NSRect text = NSMakeRect(inner.origin.x, NSMidY(inner) - height / 2, inner.size.width, height);
  self.password.frame = NSInsetRect(text, -self.password.fragmentPadding, 0);
}
- (void)viewDidChangeBackingProperties {
  [super viewDidChangeBackingProperties];
  if (!self.window || !self.nodes.count) return;
  pcc_doc_backing(self.nodes, self.window.backingScaleFactor);
  pcc_doc_layout(self.nodes[0], self.bounds);
  [self positionPassword];
  [self positionInsertion];
  [self setNeedsDisplay:YES];
}
- (void)layout {
  [super layout];
  if (self.password || self.caret) {
    pcc_doc_layout(self.nodes[0], self.bounds);
    [self positionPassword];
    [self positionInsertion];
  }
}
- (void)bindPassword:(NSInteger)index keepEditor:(BOOL)keep {
  if (!keep && self.password) {
    [self.password abortEditing];
    self.password.stringValue = @"";
    self.password.delegate = nil;
    [self.password removeFromSuperview];
    self.password = nil;
    self.edited = NO;
  }
  self.passwordNode = index;
  if (index < 0) return;
  PCCDocumentNode *node = self.nodes[index];
  if (!self.password) {
    PCCDocumentSecureField *field = [PCCDocumentSecureField new];
    field.bezeled = NO;
    field.bordered = NO;
    field.drawsBackground = NO;
    // The empty, borderless cell's intrinsic width is the two line
    // fragment insets. Measure it before installing a placeholder or value.
    field.fragmentPadding = field.cell.cellSize.width / 2;
    field.formatter = [PCCPasswordFormatter new];
    field.delegate = self;
    self.password = field;
    [self addSubview:field];
  }
  node.hasEditor = YES;
  self.password.font = pcc_doc_font(node);
  self.password.textColor = node.style[@"color"] ? pcc_doc_color(node.style[@"color"]) : NSColor.textColor;
  self.password.focusRingType = [node.style[@"outline"] isEqual:@"none"] ?
      NSFocusRingTypeNone : NSFocusRingTypeDefault;
  NSString *hint = node.source[@"attributes"][@"placeholder"];
  self.password.placeholderAttributedString = hint.length ?
      [[NSAttributedString alloc] initWithString:hint attributes:pcc_doc_placeholder_attributes(node)] : nil;
  self.password.accessibilityLabel = node.source[@"attributes"][@"aria-label"] ?: hint;
  [self positionPassword];
}
- (BOOL)isFlipped {
  return YES;
}
- (BOOL)isOpaque {
  return NO;
}
- (void)drawRect:(NSRect)dirty {
  [NSColor.clearColor setFill];
  NSRectFillUsingOperation(self.bounds, NSCompositingOperationCopy);
  if (self.nodes.count) {
    PCCDocumentNode *root = self.nodes[0];
    pcc_doc_layout(root, NSMakeRect(0, 0, self.bounds.size.width,
                                    self.bounds.size.height));
    pcc_doc_draw(root, self.images, self.window.backingScaleFactor);
  }
  if ((self.actions || self.status) && !self.status.length) return;
  NSRect footer = NSMakeRect(0, MAX(0, self.bounds.size.height - 30),
                             self.bounds.size.width, 30);
  [[NSColor colorWithSRGBRed:.12 green:.14 blue:.18 alpha:.94] setFill];
  NSRectFill(footer);
  NSString *status =
      self.status ?: @"Read-only translated preview · backend not connected";
  [status drawInRect:NSInsetRect(footer, 12, 7)
      withAttributes:@{
        NSFontAttributeName : [NSFont systemFontOfSize:11],
        NSForegroundColorAttributeName : NSColor.whiteColor
      }];
}
- (BOOL)acceptsFirstMouse:(NSEvent *)event {
  if (self.firstMouse) return self.firstMouse.boolValue;
  return self.actions || self.enabledButtons.count > 0 || [super acceptsFirstMouse:event];
}
- (NSInteger)buttonAtEvent:(NSEvent *)event {
  NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
  for (PCCDocumentNode *node in self.nodes.reverseObjectEnumerator) {
    if (!node.hidden && !node.invisible && NSPointInRect(p, node.frame) &&
        [node.source[@"tag"] isEqual:@"button"] &&
        !node.source[@"attributes"][@"disabled"])
      return [node.source[@"index"] integerValue];
  }
  return -1;
}
- (void)mouseDown:(NSEvent *)event {
  if (self.window.styleMask & NSWindowStyleMaskFullSizeContentView) {
    NSPoint point = [self convertPoint:event.locationInWindow fromView:nil];
    for (PCCDocumentNode *node in self.nodes.reverseObjectEnumerator) {
      if (node.hidden || node.invisible || !NSPointInRect(point, node.frame)) continue;
      NSString *region = node.style[@"app-region"] ?: node.style[@"-webkit-app-region"];
      if ([region isEqual:@"no-drag"]) break;
      if ([region isEqual:@"drag"]) {
        self.pressedButton = -1;
        [self.window performWindowDragWithEvent:event];
        return;
      }
    }
  }
  if (self.actions) {
    self.pressedButton = [self actionAtEvent:event];
    if (self.pressedButton >= 0)
      [self.window makeFirstResponder:self];
    return;
  }
  if (self.password && NSPointInRect([self convertPoint:event.locationInWindow fromView:nil],
                                     self.nodes[self.passwordNode].frame)) {
    [self.window makeFirstResponder:self.password];
    return;
  }
  NSInteger index = [self buttonAtEvent:event];
  self.pressedButton = -1;
  if (index < 0) return;
  if ([self.enabledButtons containsIndex:index]) self.pressedButton = index;
  else {
    self.status = @"This action is unavailable.";
    [self setNeedsDisplay:YES];
  }
}
- (void)mouseUp:(NSEvent *)event {
  NSInteger pressed = self.pressedButton;
  self.pressedButton = -1;
  if (self.actions) {
    if (pressed >= 0 && [self actionAtEvent:event] == pressed) {
      if ([self canEdit:pressed]) [self setEditingNode:pressed];
      [self queuePointer:event node:pressed];
    }
    return;
  }
  if (pressed >= 0 && self.pendingButton < 0 && [self buttonAtEvent:event] == pressed)
    self.pendingButton = pressed;
}
@end
static char pcc_doc_key;
static BOOL pcc_doc_known(void *handle) {
  if (![NSThread isMainThread] || !handle)
    return NO;
  for (NSWindow *window in pcc_fs_windows)
    if ((__bridge void *)window == handle)
      return YES;
  return NO;
}
int32_t pcc_gui_document_present(void *handle, const uint8_t *bytes,
                                 uint64_t size) {
  return pcc_gui_document_present_with_password(handle, bytes, size, -1);
}
int32_t pcc_gui_document_present_with_password(void *handle, const uint8_t *bytes,
                                               uint64_t size, int64_t index) {
  @autoreleasepool {
    if (!pcc_doc_known(handle) || !bytes || size == 0 ||
        size > 16 * 1024 * 1024)
      return 2;
    NSData *data = [NSData dataWithBytes:bytes length:(NSUInteger)size];
    NSError *error = nil;
    id raw =
        [NSJSONSerialization JSONObjectWithData:data options:0 error:&error];
    if (![raw isKindOfClass:NSDictionary.class] ||
        ![raw[@"schema"] isEqual:@"t2-browser-presentation-v1"])
      return 3;
    NSArray *rows = raw[@"nodes"];
    if (![rows isKindOfClass:NSArray.class] || rows.count == 0 ||
        rows.count > 10000)
      return 3;
    double width = [raw[@"width"] doubleValue],
           height = [raw[@"height"] doubleValue];
    if (width < 1 || height < 1 || width > 8192 || height > 8192)
      return 3;
    NSMutableArray<PCCDocumentNode *> *nodes = [NSMutableArray array];
    for (NSUInteger i = 0; i < rows.count; i++) {
      NSDictionary *row = rows[i];
      if (![row isKindOfClass:NSDictionary.class] ||
          [row[@"index"] integerValue] != (NSInteger)i ||
          ![row[@"children"] isKindOfClass:NSArray.class] ||
          ![row[@"attributes"] isKindOfClass:NSDictionary.class] ||
          ![row[@"styles"] isKindOfClass:NSArray.class] ||
          ![row[@"tag"] isKindOfClass:NSString.class] ||
          ![row[@"text"] isKindOfClass:NSString.class] ||
          ![row[@"name"] isKindOfClass:NSString.class])
        return 3;
      PCCDocumentNode *node = [[PCCDocumentNode alloc] init];
      node.source = row;
      node.children = [NSMutableArray array];
      [nodes addObject:node];
    }
    NSMutableSet *seen = [NSMutableSet set];
    NSMutableArray *stack = [NSMutableArray arrayWithObject:@0];
    while (stack.count) {
      NSNumber *key = stack.lastObject;
      [stack removeLastObject];
      if ([seen containsObject:key])
        return 3;
      [seen addObject:key];
      PCCDocumentNode *n = nodes[key.unsignedIntegerValue];
      for (id child in n.source[@"children"]) {
        if (![child isKindOfClass:NSNumber.class])
          return 3;
        NSInteger index = [child integerValue];
        if (index < 0 || index >= (NSInteger)nodes.count ||
            [nodes[index] source][@"parent"] == nil ||
            [[nodes[index] source][@"parent"] integerValue] != key.integerValue)
          return 3;
        [n.children addObject:nodes[index]];
        [stack addObject:child];
      }
    }
    for (PCCDocumentNode *n in nodes) {
      for (id value in [n.source[@"attributes"] allValues])
        if (![value isKindOfClass:NSString.class])
          return 3;
      for (NSDictionary *row in n.source[@"styles"]) {
        if (![row isKindOfClass:NSDictionary.class] ||
            ![row[@"name"] isKindOfClass:NSString.class] ||
            (row[@"pseudo"] && ![row[@"pseudo"] isKindOfClass:NSString.class]) ||
            ![row[@"value"] isKindOfClass:NSString.class])
          return 3;
        for (NSString *key in @[ @"important", @"ids", @"classes", @"types" ])
          if (![row[key] isKindOfClass:NSNumber.class] ||
              [row[key] doubleValue] < 0 || [row[key] doubleValue] > 10000)
            return 3;
      }
    }
    if (!pcc_doc_check_focus(raw[@"focus"], nodes, seen) ||
        !pcc_doc_check_caret(raw[@"caret"], nodes, seen) || (index >= 0 && raw[@"caret"])) return 3;
    NSWindow *window = (__bridge NSWindow *)handle;
    PCCDocumentView *previous = objc_getAssociatedObject(window, &pcc_doc_key);
    pcc_doc_backing(nodes, window.backingScaleFactor);
    pcc_doc_styles(nodes[0], nil, 0, previous.nodes);
    NSMutableDictionary *images = [NSMutableDictionary dictionary];
    id assets = raw[@"images"];
    if ([assets isKindOfClass:NSArray.class])
      for (NSDictionary *asset in assets) {
        NSInteger w = [asset[@"width"] integerValue],
                  h = [asset[@"height"] integerValue];
        NSData *pixels = pcc_doc_hex(asset[@"pixels_hex"]);
        if (w <= 0 || h <= 0 || w > 8192 || h > 8192 ||
            pixels.length != (NSUInteger)w * (NSUInteger)h * 4)
          continue;
        CGDataProviderRef provider =
            CGDataProviderCreateWithCFData((__bridge CFDataRef)pixels);
        CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
        CGImageRef cg =
            CGImageCreate(w, h, 8, 32, w * 4, space,
                          kCGImageAlphaLast | kCGBitmapByteOrder32Big, provider,
                          NULL, false, kCGRenderingIntentDefault);
        if (cg) {
          NSImage *image =
              [[NSImage alloc] initWithCGImage:cg size:NSMakeSize(w, h)];
          PCCDocumentImage *entry = [PCCDocumentImage new];
          entry.image = image;
          if ([asset[@"mime"] isEqual:@"image/svg+xml"]) {
            NSData *encoded = pcc_doc_hex(asset[@"encoded_hex"]);
            NSString *aspect = pcc_doc_svg_aspect(encoded);
            if (!aspect)
              return 3;
            NSImage *vector = [[NSImage alloc] initWithData:encoded];
            if (!vector || vector.size.width != w || vector.size.height != h)
              return 3;
            entry.image = vector;
          }
          if ([asset[@"mime"] isEqual:@"image/svg+xml"])
            entry.aspect =
                pcc_doc_svg_aspect(pcc_doc_hex(asset[@"encoded_hex"]));
          if (asset[@"request"])
            images[asset[@"request"]] = entry;
          if (asset[@"url"])
            images[asset[@"url"]] = entry;
          CGImageRelease(cg);
        }
        CGColorSpaceRelease(space);
        CGDataProviderRelease(provider);
      }
    pcc_doc_layout(nodes[0], window.contentView.bounds);
    for (NSUInteger i = 0; i < MIN(nodes.count, previous.nodes.count); ++i) {
      PCCDocumentNode *old = previous.nodes[i], *node = nodes[i];
      if (NSEqualPoints(old.scroll, NSZeroPoint) || ![old.source[@"tag"] isEqual:node.source[@"tag"]] ||
          ![(old.source[@"attributes"][@"id"] ?: @"") isEqual:node.source[@"attributes"][@"id"] ?: @""]) continue;
      pcc_doc_scroll(node, old.scroll, NULL);
    }
    pcc_doc_vectors(nodes, previous.nodes);
    if (index < -1 || index >= (int64_t)nodes.count) return 3;
    if (index >= 0) {
      PCCDocumentNode *node = nodes[index];
      NSDictionary *attrs = node.source[@"attributes"];
      if (![node.source[@"tag"] isEqual:@"input"] ||
          ![[attrs[@"type"] lowercaseString] isEqual:@"password"]) return 3;
      if (NSIsEmptyRect(node.frame) || node.hidden || node.invisible || attrs[@"disabled"] || attrs[@"readonly"])
        index = -1;
    }
    BOOL keepEditor = index >= 0 && previous.password && previous.passwordNode == index &&
        [previous.nodes[index].source[@"attributes"][@"id"] isEqual:nodes[index].source[@"attributes"][@"id"]];
    PCCDocumentView *view = previous ?: [[PCCDocumentView alloc] initWithFrame:window.contentView.bounds];
    BOOL alphaCanvas = pcc_doc_alpha_canvas(nodes[0]);
    if (view.alphaCanvas != alphaCanvas) {
      view.alphaCanvas = alphaCanvas;
      window.colorSpace = alphaCanvas ? NSColorSpace.sRGBColorSpace : nil;
    }
    view.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    view.nodes = nodes;
    view.caret = raw[@"caret"];
    view.images = images;
    view.sourceWidth = width;
    view.sourceHeight = height;
    view.status = previous.status;
    view.enabledButtons = [NSMutableIndexSet indexSet];
    view.pressedButton = -1;
    view.pendingButton = -1;
    if (!previous) [window.contentView addSubview:view];
    [view bindPassword:index keepEditor:keepEditor];
    if (view.password && raw[@"focus"]) {
      BOOL selected = [raw[@"focus"][@"node"] integerValue] == index;
      if (selected && window.isKeyWindow && [raw[@"focus"][@"active"] boolValue] &&
          !view.password.currentEditor) [window makeFirstResponder:view.password];
      if (!selected && view.password.currentEditor) [window makeFirstResponder:nil];
    }
    objc_setAssociatedObject(window, &pcc_doc_key, view,
                             OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    [view positionInsertion];
    if ([pcc_metal_view window] == window)
      pcc_metal_view.hidden = YES;
    [view setNeedsDisplay:YES];
    return 0;
  }
}
int32_t pcc_gui_document_enable_button(void *handle, int64_t index) {
  if (!pcc_doc_known(handle)) return 2;
  PCCDocumentView *view = objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view || index < 0 || index >= (int64_t)view.nodes.count ||
      ![view.nodes[index].source[@"tag"] isEqual:@"button"]) return 3;
  [view.enabledButtons addIndex:(NSUInteger)index];
  return 0;
}
int64_t pcc_gui_document_take_click(void *handle) {
  if (!pcc_doc_known(handle)) return -1;
  PCCDocumentView *view = objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view) return -1;
  NSInteger result = view.pendingButton;
  view.pendingButton = -1;
  return result;
}
int32_t pcc_gui_document_bind_events(void *handle, int64_t focus) {
  if (!pcc_doc_known(handle)) return 2;
  PCCDocumentView *view = objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view || view.password || view.enabledButtons.count ||
      focus < -1 || focus >= (int64_t)view.nodes.count) return 3;
  if (!view.actions) {
    view.actions = [NSMutableArray array];
    view.editable = -1;
    [view setNeedsDisplay:YES];
  }
  [view setEditingNode:[view canEdit:focus] ? focus : -1];
  if (view.editable >= 0) [view.window makeFirstResponder:view];
  return 0;
}
int64_t pcc_gui_document_take_event(void *handle, uint32_t *kind, uint8_t *bytes,
                                    uint32_t capacity, uint32_t *length) {
  if (!pcc_doc_known(handle) || !kind || !bytes || !length) return -1;
  PCCDocumentView *view = objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  while (view.actions.count) {
    NSDictionary *row = view.actions.firstObject;
    NSInteger index = [row[@"index"] integerValue];
    NSString *text = row[@"text"];
    NSData *pointer = row[@"pointer"];
    if (text.length > capacity / 2 || pointer.length > capacity) return -1;
    [view.actions removeObjectAtIndex:0];
    if (index < 0 || index >= (NSInteger)view.nodes.count) continue;
    PCCDocumentNode *node = view.nodes[index];
    // The producer assigns stable indexes for the life of a document.
    // Recheck the control after any intervening render or focus change.
    if (![node.source[@"tag"] isEqual:row[@"tag"]] ||
        ![(node.source[@"attributes"][@"id"] ?: @"") isEqual:row[@"id"]]) continue;
    uint32_t action = [row[@"kind"] unsignedIntValue];
    if (action == PCCDocumentActivate ? ![view canActivate:node] :
        (index != view.editable || ![view canEdit:index])) continue;
    if (action == PCCDocumentActivate && !NSEqualRects(node.frame, [row[@"frame"] rectValue])) continue;
    *kind = action;
    if (action == PCCDocumentActivate) {
      [pointer getBytes:bytes length:pointer.length];
      *length = (uint32_t)pointer.length;
      return index;
    }
    *length = (uint32_t)(text.length * 2);
    for (NSUInteger i = 0; i < text.length; ++i) {
      unichar unit = [text characterAtIndex:i];
      bytes[2*i] = unit & 255;
      bytes[2*i+1] = unit >> 8;
    }
    return index;
  }
  return -1;
}
int64_t pcc_gui_document_take_password_edit(void *handle, uint8_t *bytes,
                                            uint32_t capacity, uint32_t *length) {
  uint32_t start, end;
  return pcc_gui_document_take_password_selection(handle, bytes, capacity, length, &start, &end);
}
int64_t pcc_gui_document_take_password_selection(void *handle, uint8_t *bytes,
    uint32_t capacity, uint32_t *length, uint32_t *start, uint32_t *end) {
  if (!pcc_doc_known(handle) || !bytes || !length || !start || !end) return -1;
  PCCDocumentView *view = objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view.edited || !view.password) return -1;
  NSText *editor = view.password.currentEditor;
  NSString *text = editor.string ?: view.password.stringValue;
  NSUInteger size = text.length * 2;
  if (text.length > 4096 || size > capacity) return -1;
  NSRange selected = editor ? editor.selectedRange : NSMakeRange(text.length, 0);
  if (selected.location > text.length || selected.length > text.length - selected.location) return -1;
  for (NSUInteger i = 0; i < text.length; i++) {
    unichar unit = [text characterAtIndex:i];
    bytes[2*i] = unit & 255;
    bytes[2*i+1] = unit >> 8;
  }
  *length = (uint32_t)size;
  *start = (uint32_t)selected.location;
  *end = (uint32_t)NSMaxRange(selected);
  view.edited = NO;
  return view.passwordNode;
}
int32_t pcc_gui_document_first_mouse(void *handle, int32_t accept) {
  if (!pcc_doc_known(handle) || (accept != 0 && accept != 1)) return 2;
  PCCDocumentView *view = objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view) return 3;
  view.firstMouse = @(accept);
  return 0;
}
int32_t pcc_gui_document_status(void *handle, const char *message) {
  if (!pcc_doc_known(handle) || !message)
    return 2;
  PCCDocumentView *view =
      objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view)
    return 3;
  view.status = [NSString stringWithUTF8String:message];
  [view setNeedsDisplay:YES];
  return 0;
}
// An inline wrapper participates in its containing text box. Its border
// bounds are the union of the shaped fragments, with no independent client
// box. Never lay it out again as a block or shift its descendants.
static NSRect pcc_doc_fragment_frame(void *handle, PCCDocumentNode *node) {
  if (node.hidden) return NSZeroRect;
  if (node.hasLayout) return pcc_doc_painted_frame(node);
  if (!node.container || !pcc_doc_inline(node)) return NSZeroRect;
  if ([node.source[@"name"] isEqual:@"#text"]) {
    double rect[4];
    if (pcc_gui_document_text_rect(handle, [node.source[@"index"] longLongValue],
                                   0, (uint32_t)[node.source[@"text"] length], rect)) return NSZeroRect;
    return NSMakeRect(rect[0], rect[1], rect[2], rect[3]);
  }
  NSRect result = NSZeroRect;
  for (PCCDocumentNode *child in node.children)
    result = NSUnionRect(result, pcc_doc_fragment_frame(handle, child));
  return result;
}
int32_t pcc_gui_document_rect(void *handle, int64_t index, double *xywh) {
  if (!pcc_doc_known(handle) || !xywh)
    return 2;
  PCCDocumentView *view =
      objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view || index < 0 || index >= (int64_t)view.nodes.count)
    return 3;
  pcc_doc_layout(view.nodes[0], NSMakeRect(0, 0, view.bounds.size.width,
                                           view.bounds.size.height));
  NSRect r = pcc_doc_fragment_frame(handle, view.nodes[index]);
  xywh[0] = r.origin.x;
  xywh[1] = r.origin.y;
  xywh[2] = r.size.width;
  xywh[3] = r.size.height;
  return 0;
}
int32_t pcc_gui_document_scroll(void *handle, int64_t index, uint32_t axes,
                                double x, double y, double *result) {
  if (!pcc_doc_known(handle) || !result || axes > 3 || !isfinite(x) || !isfinite(y)) return 2;
  PCCDocumentView *view = objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view || index < 0 || index >= (int64_t)view.nodes.count) return 3;
  pcc_doc_layout(view.nodes[0], view.bounds);
  PCCDocumentNode *node = view.nodes[index];
  NSPoint requested = node.scroll;
  if (axes & 1) requested.x = x;
  if (axes & 2) requested.y = y;
  if (pcc_doc_scroll(node, requested, result)) {
    [view positionPassword];
    [view positionInsertion];
    [view setNeedsDisplay:YES];
  }
  return 0;
}
int32_t pcc_gui_document_text_rect(void *handle, int64_t index, uint32_t start, uint32_t end,
                                   double *xywh) {
  if (!pcc_doc_known(handle) || !xywh) return 2;
  PCCDocumentView *view = objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view || index < 0 || index >= (int64_t)view.nodes.count) return 3;
  PCCDocumentNode *subject = view.nodes[index], *owner = subject;
  NSString *source = subject.source[@"text"];
  if (![subject.source[@"name"] isEqual:@"#text"] || start > end || end > source.length) return 3;
  for (int i = 0; i < 4; ++i) xywh[i] = 0;
  pcc_doc_layout(view.nodes[0], view.bounds);
  // Inline descendants of the painted text box share one attributed string.
  // Never measure a detached or hidden wrapper as an independent line.
  for (NSUInteger depth = 0; depth < view.nodes.count && NSIsEmptyRect(owner.frame); ++depth) {
    NSInteger at = [owner.source[@"parent"] integerValue];
    if (at < 0 || at >= (NSInteger)view.nodes.count || owner.hidden) return 0;
    owner = view.nodes[at];
  }
  if (!pcc_doc_textbox(owner) || NSIsEmptyRect(owner.frame)) return 0;
  NSMutableAttributedString *text = [[NSMutableAttributedString alloc] initWithString:@""];
  NSUInteger origin = NSNotFound;
  pcc_doc_append_runs(owner, text, subject, &origin, owner.opacity);
  if (origin == NSNotFound) return 0;
  NSUInteger low = origin + pcc_doc_run_text(subject, [source substringToIndex:start]).length;
  NSUInteger high = origin + pcc_doc_run_text(subject, [source substringToIndex:end]).length;
  NSRect box = pcc_doc_inner(owner);
  NSArray<NSValue *> *parts = pcc_doc_lines(owner, text, box.size.width);
  BOOL centered = [owner.style[@"text-align"] isEqual:@"center"] ||
                  [owner.style[@"justify-content"] isEqual:@"center"];
  CGFloat y = NSMinY(box);
  if ([owner.style[@"align-items"] isEqual:@"center"])
    y += (box.size.height - owner.lineHeight * parts.count) / 2;
  NSRect result = NSZeroRect;
  BOOL measured = NO;
  for (NSValue *part in parts) {
    NSRange range = part.rangeValue;
    NSUInteger a = MAX(low, range.location), b = MIN(high, NSMaxRange(range));
    if (a < b || (a == b && low == high)) {
      NSAttributedString *fragment = [text attributedSubstringFromRange:range];
      CTLineRef line = CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)fragment);
      CGFloat ascent = 0, descent = 0;
      CGFloat width = CTLineGetTypographicBounds(line, &ascent, &descent, NULL);
      CGFloat first = CTLineGetOffsetForStringIndex(line, a - range.location, NULL);
      CGFloat last = CTLineGetOffsetForStringIndex(line, b - range.location, NULL);
      // Core Text treats the last cluster's tracking as trailing white
      // space. The CSS range covers the full advance, including that gap.
      if (fragment.length && b == NSMaxRange(range)) {
        NSNumber *gap = [fragment attribute:(__bridge NSString *)kCTTrackingAttributeName
                                   atIndex:fragment.length - 1 effectiveRange:nil];
        if (gap && fabs(width - last - gap.doubleValue) < 0.001) {
          last = width;
          if (a == b) first = last;
        }
      }
      CFRelease(line);
      PCCDocumentLine lineBox = pcc_doc_line_metrics(y, owner.lineHeight, view.window.backingScaleFactor,
                                                     ascent, descent);
      CGFloat x = NSMinX(box) + (centered ? (box.size.width - width) / 2 : 0);
      NSRect fragmentRect = NSMakeRect(x + MIN(first, last), lineBox.top,
                                       fabs(last - first), lineBox.height);
      result = measured ? NSUnionRect(result, fragmentRect) : fragmentRect;
      measured = YES;
      if (low == high) break;
    }
    y += owner.lineHeight;
  }
  xywh[0] = NSMinX(result);
  xywh[1] = NSMinY(result);
  xywh[2] = result.size.width;
  xywh[3] = result.size.height;
  return 0;
}
static int32_t pcc_doc_visible_region(void *handle, int64_t index, BOOL text) {
  if (!pcc_doc_known(handle)) return 0;
  PCCDocumentView *view = objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  if (!view || index < 0 || index >= (int64_t)view.nodes.count) return 0;
  PCCDocumentNode *node = view.nodes[index];
  if (node.invisible || node.opacity <= 0) return 0;
  double r[4];
  if (text) {
    NSUInteger length = [node.source[@"text"] length];
    if (!length || length > UINT32_MAX ||
        pcc_gui_document_text_rect(handle, index, 0, (uint32_t)length, r)) return 0;
  } else if ([node.style[@"display"] isEqual:@"contents"] ||
             pcc_gui_document_rect(handle, index, r)) return 0;
  NSRect visible = NSIntersectionRect(view.bounds, NSMakeRect(r[0], r[1], r[2], r[3]));
  for (PCCDocumentNode *at = node; at; at = at.container) {
    if (at.hidden || pcc_doc_fully_clipped(at) || NSIsEmptyRect(visible)) return 0;
    if (pcc_doc_clips(at, YES) || pcc_doc_clips(at, NO))
      visible = NSIntersectionRect(visible, at.frame);
    if (at == view.nodes[0]) return !NSIsEmptyRect(visible);
  }
  return 0;
}
// Optional diagnostic for a committed frame. Report measured, visible
// principal boxes. No document text, input, CSS selectors or URLs are copied.
static NSArray *pcc_doc_ink_channels(NSColor *ink) {
  NSColor *color = [ink colorUsingColorSpace:NSColorSpace.sRGBColorSpace];
  return @[@(lround(color.redComponent * 255)), @(lround(color.greenComponent * 255)),
           @(lround(color.blueComponent * 255)), @(lround(color.alphaComponent * 255))];
}
static NSArray *pcc_doc_color_channels(NSString *source) {
  return pcc_doc_ink_channels(pcc_doc_color(source));
}
// Inspect the same text and immediate child text as a browser platform
// font query. Clipping affects paint, but does not change font selection.
static void pcc_doc_child_fonts(PCCDocumentNode *node, NSMutableSet<NSString *> *faces) {
  if (node.hidden) return;
  for (PCCDocumentNode *textNode in node.children) {
    if (![textNode.source[@"name"] isEqual:@"#text"]) continue;
    NSMutableAttributedString *text = [[NSMutableAttributedString alloc] initWithString:@""];
    pcc_doc_runs(textNode, text);
    if (!text.length) continue;
    CTLineRef line = CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)text);
    for (id item in (__bridge NSArray *)CTLineGetGlyphRuns(line)) {
      CTRunRef run = (__bridge CTRunRef)item;
      NSDictionary *attrs = (__bridge NSDictionary *)CTRunGetAttributes(run);
      CTFontRef font = (__bridge CTFontRef)attrs[NSFontAttributeName];
      if (font && CTRunGetGlyphCount(run))
        [faces addObject:CFBridgingRelease(CTFontCopyPostScriptName(font))];
    }
    CFRelease(line);
  }
}
NSDictionary *pcc_gui_document_layout_observation(void *handle) {
  if (!pcc_doc_known(handle)) return nil;
  NSWindow *window = (__bridge NSWindow *)handle;
  PCCDocumentView *view = objc_getAssociatedObject(window, &pcc_doc_key);
  if (!view) return nil;
  NSMutableArray *rows = [NSMutableArray array];
  for (PCCDocumentNode *node in view.nodes) {
    if (node.hidden || node.invisible || ![node.source[@"tag"] length]) continue;
    NSRect frame = pcc_doc_fragment_frame(handle, node);
    if (NSIsEmptyRect(frame)) continue;
    NSMutableSet<NSString *> *fonts = [NSMutableSet set];
    if (node.hasEditor && view.password.font)
      [fonts addObject:CFBridgingRelease(CTFontCopyPostScriptName((__bridge CTFontRef)view.password.font))];
    pcc_doc_child_fonts(node, fonts);
    for (PCCDocumentNode *child in node.children) pcc_doc_child_fonts(child, fonts);
    [rows addObject:@{
      @"index":node.source[@"index"], @"x":@(NSMinX(frame)), @"y":@(NSMinY(frame)),
      @"width":@(NSWidth(frame)), @"height":@(NSHeight(frame)),
      @"fonts":[fonts.allObjects sortedArrayUsingSelector:@selector(compare:)],
      @"svgTransform":node.svgTransformKnown ? @[@(node.svgScale.width), @0, @0, @(node.svgScale.height), @0, @0] : @[],
      @"clientWidth":@(MAX(0, NSWidth(node.frame) - 2 * pcc_doc_border(node, NSWidth(node.frame)) -
                                 pcc_doc_gutters(node, NSWidth(node.frame)))),
      @"fontSize":@(node.fontSize), @"lineHeight":@(node.lineHeight), @"opacity":@(node.opacity),
      @"borderWidth":@(pcc_doc_border(node, NSWidth(frame))), @"radius":@(pcc_doc_radius(node)),
      @"corner":@(pcc_doc_corner(node)),
      @"color":pcc_doc_color_channels(node.style[@"color"] ?: @"black"),
      @"background":pcc_doc_color_channels(node.style[@"background-color"] ?: node.style[@"background"]),
      @"borderColor":pcc_doc_color_channels(node.style[@"border-color"] ?: @"transparent")
    }];
  }
  NSMutableDictionary *result = [@{@"width":@(NSWidth(view.bounds)), @"height":@(NSHeight(view.bounds)),
           @"scale":@(window.backingScaleFactor), @"nodes":rows} mutableCopy];
  if (view.password) {
    NSAttributedString *hint = view.password.placeholderAttributedString;
    NSColor *ink = hint.length ? [hint attribute:NSForegroundColorAttributeName atIndex:0 effectiveRange:nil] : nil;
    result[@"secureEditor"] = @{@"node":@(view.passwordNode),
        @"active":@(view.password.currentEditor != nil && window.firstResponder == view.password.currentEditor),
        @"placeholderColor":ink ? pcc_doc_ink_channels(ink) : @[]};
  }
  if (view.caret) {
    NSRect caret = view.caretRect;
    NSColor *ink = [[view insertionColor] colorUsingColorSpace:NSColorSpace.sRGBColorSpace];
    result[@"caret"] = @{@"x":@(NSMinX(caret)), @"y":@(NSMinY(caret)), @"width":@(NSWidth(caret)),
                          @"height":@(NSHeight(caret)), @"attached":(view.insertion.superview == view ? @YES : @NO),
                          @"color":@[@(lround(255*ink.redComponent)), @(lround(255*ink.greenComponent)),
                                     @(lround(255*ink.blueComponent)), @(lround(255*ink.alphaComponent))]};
  }
  return result;
}
int32_t pcc_gui_document_visible_text(void *handle, int64_t index) {
  return pcc_doc_visible_region(handle, index, YES);
}
int32_t pcc_gui_document_visible_box(void *handle, int64_t index) {
  return pcc_doc_visible_region(handle, index, NO);
}
int32_t pcc_gui_document_measure(void *handle, int64_t index, PCCDocumentBox *box) {
  if (!box) return 2;
  double r[4];
  int32_t status = pcc_gui_document_rect(handle, index, r);
  if (status) return status;
  NSWindow *window = (__bridge NSWindow *)handle;
  PCCDocumentView *view = objc_getAssociatedObject(window, &pcc_doc_key);
  PCCDocumentNode *node = view.nodes[index];
  *box = (PCCDocumentBox){.scale = window.backingScaleFactor};
  if (node.hidden || [node.style[@"display"] isEqual:@"contents"]) return 0;
  box->x = r[0]; box->y = r[1]; box->width = r[2]; box->height = r[3];
  // Client and content dimensions remain in the untransformed layout.
  r[2] = node.frame.size.width;
  r[3] = node.frame.size.height;
  box->left = pcc_doc_edge(node, @"padding", @"left", r[2]);
  box->top = pcc_doc_edge(node, @"padding", @"top", r[2]);
  box->right = pcc_doc_edge(node, @"padding", @"right", r[2]);
  box->bottom = pcc_doc_edge(node, @"padding", @"bottom", r[2]);
  CGFloat border = pcc_doc_border(node, r[2]);
  box->client_width = MAX(0, r[2] - 2 * border - pcc_doc_gutters(node, r[2]));
  box->client_height = MAX(0, r[3] - 2 * border);
  box->content_width = MAX(0, box->client_width - box->left - box->right);
  box->content_height = MAX(0, box->client_height - box->top - box->bottom);
  box->column_gap = pcc_doc_gap(node, YES, box->content_width);
  return 0;
}
int64_t pcc_gui_document_node_count(void *handle) {
  if (!pcc_doc_known(handle))
    return -1;
  PCCDocumentView *view =
      objc_getAssociatedObject((__bridge NSWindow *)handle, &pcc_doc_key);
  return view ? (int64_t)view.nodes.count : 0;
}
