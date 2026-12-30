#include "pcc_gui_document.h"
#import <AppKit/AppKit.h>
#include <stdio.h>
#include <stdlib.h>
#include "pcc_gui_document_events.inc"

// A regression is a failed test. Leave macOS crash reporting to actual
// faults in the native bridge, even in builds compiled with NDEBUG.
#define CHECK(condition) do { \
  if (!(condition)) { \
    fprintf(stderr, "%s:%d: check failed: %s\n", __FILE__, __LINE__, #condition); \
    exit(EXIT_FAILURE); \
  } \
} while (0)
extern void *pcc_gui_metal_window_create(const char *, int64_t, int64_t);
extern int64_t pcc_gui_metal_window_close(void *);
extern int64_t pcc_gui_metal_window_is_closed(void *);
static NSDictionary *rule(NSString *name, NSString *value) {
  return @{
    @"name" : name,
    @"value" : value,
    @"important" : @NO,
    @"ids" : @0,
    @"classes" : @0,
    @"types" : @0
  };
}
static NSDictionary *node(int index, int parent, NSString *tag,
                          NSArray *children, NSArray *styles) {
  return @{
    @"index" : @(index),
    @"parent" : @(parent),
    @"tag" : tag,
    @"name" : tag.length ? tag : @"#document",
    @"text" : @"",
    @"attributes" : @{},
    @"children" : children,
    @"styles" : styles
  };
}
int main(void) {
  @autoreleasepool {
    [NSApplication sharedApplication];
    // The target node alone cannot identify the event under test.
    NSDictionary *insert = @{@"action":@"insert", @"text":@"A🍜"};
    uint8_t packet[] = {65, 0, 0x3c, 0xd8, 0x5c, 0xdf};
    CHECK(pcc_doc_exercise_packet(insert, PCCDocumentInsert, packet, sizeof(packet)));
    CHECK(!pcc_doc_exercise_packet(insert, PCCDocumentActivate, packet, sizeof(packet)));
    CHECK(!pcc_doc_exercise_packet(insert, PCCDocumentInsert, packet, sizeof(packet) - 2));
    packet[4]++;
    CHECK(!pcc_doc_exercise_packet(insert, PCCDocumentInsert, packet, sizeof(packet)));
    CHECK(!pcc_doc_exercise_packet(@{@"action":@"enter"}, PCCDocumentBackspace, NULL, 0));

    void *window = pcc_gui_metal_window_create("Document fixture", 300, 200);
    CHECK(window);
    CHECK(pcc_gui_metal_window_is_closed(window) == 0);
    [(__bridge NSWindow *)window orderOut:nil];
    CHECK(pcc_gui_metal_window_is_closed(window) == 0);
    NSArray *nodes = @[
      node(0, -1, @"", @[ @1 ], @[]),
      node(1, 0, @"div", @[ @2, @3 ],
           @[
             rule(@"display", @"flex"), rule(@"flex-direction", @"column"),
             rule(@"width", @"100%"), rule(@"height", @"100%"),
             rule(@"padding", @"10px"), rule(@"gap", @"8px")
           ]),
      node(2, 1, @"button", @[], @[ rule(@"height", @"20px") ]),
      node(3, 1, @"div", @[], @[ rule(@"flex", @"1") ])
    ];
    NSDictionary *input = @{
      @"schema" : @"t2-browser-presentation-v1",
      @"width" : @300,
      @"height" : @200,
      @"nodes" : nodes
    };
    NSData *data = [NSJSONSerialization dataWithJSONObject:input
                                                   options:0
                                                     error:nil];
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    double box[4];
    CHECK(pcc_gui_document_rect(window, 2, box) == 0);
    CHECK(box[0] == 10 && box[1] == 10 && box[2] == 280 && box[3] == 20);
    CHECK(pcc_gui_document_rect(window, 3, box) == 0);
    CHECK(box[1] == 38 && box[3] == 152);
    CHECK(pcc_gui_document_present(window, (const uint8_t *)"{}", 2) == 3);
    CHECK(pcc_gui_document_node_count(window) == 4);
    NSWindow *native = (__bridge NSWindow *)window;
    NSView *view = native.contentView.subviews.lastObject;
    // Repeated measurements share a frame. Width and height changes must
    // invalidate the old layout even before the next draw.
    for (int i = 0; i < 2; ++i) {
      [view setFrameSize:NSMakeSize(440, 310)];
      PCCDocumentBox measured;
      CHECK(pcc_gui_document_measure(window, 2, &measured) == 0);
      CHECK(measured.width == 420 && measured.height == 20);
      CHECK(pcc_gui_document_rect(window, 3, box) == 0);
      CHECK(box[2] == 420 && box[3] == 262);
      [view setFrameSize:NSMakeSize(300, 200)];
      CHECK(pcc_gui_document_rect(window, 3, box) == 0);
      CHECK(box[2] == 280 && box[3] == 152);
    }
    CHECK(pcc_gui_document_enable_button(window, 1) != 0);
    CHECK(pcc_gui_document_enable_button(window, 2) == 0);
    NSPoint point = [view convertPoint:NSMakePoint(12, 12) toView:nil];
    NSEvent *(^mouse)(NSEventType,NSPoint) = ^NSEvent *(NSEventType kind, NSPoint location) {
      return [NSEvent mouseEventWithType:kind location:location modifierFlags:0 timestamp:0
                           windowNumber:native.windowNumber context:nil eventNumber:0 clickCount:1 pressure:1];
    };
    [view mouseDown:mouse(NSEventTypeLeftMouseDown,point)];
    [view mouseUp:mouse(NSEventTypeLeftMouseUp,NSMakePoint(-1,-1))];
    CHECK(pcc_gui_document_take_click(window) == -1);
    [view mouseDown:mouse(NSEventTypeLeftMouseDown,point)];
    [view mouseUp:mouse(NSEventTypeLeftMouseUp,point)];
    CHECK(pcc_gui_document_take_click(window) == 2);
    CHECK(pcc_gui_document_take_click(window) == -1);
    [view mouseDown:mouse(NSEventTypeLeftMouseDown,point)];
    [view mouseUp:mouse(NSEventTypeLeftMouseUp,point)];
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_take_click(window) == -1);
    NSMutableArray *withInput = [nodes mutableCopy];
    NSMutableDictionary *fieldNode = [node(3, 1, @"input", @[], @[rule(@"flex", @"1")]) mutableCopy];
    fieldNode[@"attributes"] = @{@"type":@"password", @"id":@"pw", @"placeholder":@"Test"};
    withInput[3] = fieldNode;
    NSMutableDictionary *form = [input mutableCopy];
    form[@"nodes"] = withInput;
    NSData *(^encode)(void) = ^{ return [NSJSONSerialization dataWithJSONObject:form options:0 error:nil]; };
    data = encode();
    CHECK(pcc_gui_document_present_with_password(window, data.bytes, data.length, 2) == 3);
    CHECK(pcc_gui_document_present_with_password(window, data.bytes, data.length, 3) == 0);
    NSSecureTextField *field = (NSSecureTextField *)view.subviews.lastObject;
    CHECK([field isKindOfClass:NSSecureTextField.class]);
    CHECK([native makeFirstResponder:field] && field.currentEditor);
    // A borderless field still has native fragment insets. Its text origin
    // must match the CSS content box while the real field editor owns input.
    NSTextView *secureEditor = (NSTextView *)field.currentEditor;
    CGFloat inset = secureEditor.textContainer.lineFragmentPadding;
    CHECK(pcc_gui_document_rect(window, 3, box) == 0);
    CHECK(fabs(NSMinX(field.frame) + inset - box[0]) < .01);
    CHECK(fabs(NSWidth(field.frame) - 2 * inset - box[2]) < .01);
    [(NSTextView *)field.currentEditor insertText:@"test" replacementRange:NSMakeRange(0, 0)];
    uint8_t edit[8];
    uint32_t count = 0;
    CHECK(pcc_gui_document_take_password_edit(window, edit, 7, &count) == -1);
    CHECK(pcc_gui_document_take_password_edit(window, edit, 8, &count) == 3);
    CHECK(count == 8 && memcmp(edit, "t\0e\0s\0t\0", 8) == 0);
    CHECK(pcc_gui_document_take_password_edit(window, edit, 8, &count) == -1);
    [(NSTextView *)field.currentEditor insertText:@"A😀B" replacementRange:NSMakeRange(0, 4)];
    field.currentEditor.selectedRange = NSMakeRange(1, 2);
    uint32_t start = 0, end = 0;
    CHECK(pcc_gui_document_take_password_selection(window, edit, 8, &count, &start, NULL) == -1);
    CHECK(pcc_gui_document_take_password_selection(window, edit, 8, &count, &start, &end) == 3);
    CHECK(count == 8 && start == 1 && end == 3);
    CHECK(pcc_gui_document_take_password_edit(window, edit, 8, &count) == -1);
    [(NSTextView *)field.currentEditor insertText:@"test" replacementRange:NSMakeRange(0, 4)];
    CHECK(pcc_gui_document_take_password_edit(window, edit, 8, &count) == 3);
    CHECK(pcc_gui_document_present_with_password(window, data.bytes, data.length, 3) == 0);
    CHECK(field.currentEditor && [field.currentEditor.string isEqual:@"test"]);
    form[@"focus"] = @{@"node":@(-1), @"active":@NO};
    data = encode();
    CHECK(pcc_gui_document_present_with_password(window, data.bytes, data.length, 3) == 0);
    CHECK(!field.currentEditor && [field.stringValue isEqual:@"test"]);
    CHECK(pcc_gui_document_take_password_edit(window, edit, 8, &count) == -1);
    [form removeObjectForKey:@"focus"];
    fieldNode[@"attributes"] = @{@"type":@"password", @"id":@"pw", @"disabled":@""};
    data = encode();
    CHECK(pcc_gui_document_present_with_password(window, data.bytes, data.length, 3) == 0);
    CHECK(!field.superview && !field.stringValue.length);
    void (^grid)(NSArray *, double, double) = ^(NSArray *rules, double x, double y) {
      NSArray *base = @[rule(@"display", @"grid"), rule(@"height", @"100%")];
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], [base arrayByAddingObjectsFromArray:rules]),
        node(2, 1, @"button", @[], @[rule(@"width", @"80px"), rule(@"height", @"40px")])
      ];
      NSData *frame = encode();
      CHECK(pcc_gui_document_present(window, frame.bytes, frame.length) == 0);
      double rect[4];
      CHECK(pcc_gui_document_rect(window, 2, rect) == 0);
      CHECK(rect[0] == x && rect[1] == y && rect[2] == 80 && rect[3] == 40);
    };
    grid(@[rule(@"place-items", @"center")], 110, 80);
    grid(@[rule(@"place-items", @"start center")], 110, 0);
    grid(@[rule(@"place-items", @"center"), rule(@"justify-items", @"start")], 0, 80);
    grid(@[rule(@"align-items", @"start"), rule(@"place-items", @"center")], 110, 80);
    void (^card)(NSString *, double, double) = ^(NSString *axis, double w, double h) {
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], @[rule(@"display", @"grid"), rule(@"height", @"100%"),
                                  rule(@"place-items", @"center")]),
        node(2, 1, @"div", @[@3, @4], @[rule(@"display", @"flex"), rule(@"gap", @"10px"),
                                       rule(@"max-width", @"140px"), rule(@"flex-direction", axis)]),
        node(3, 2, @"div", @[], @[rule(@"width", @"80px"), rule(@"height", @"30px")]),
        node(4, 2, @"div", @[], @[rule(@"width", @"60px"), rule(@"height", @"20px")])
      ];
      NSData *frame = encode();
      CHECK(pcc_gui_document_present(window, frame.bytes, frame.length) == 0);
      double rect[4];
      CHECK(pcc_gui_document_rect(window, 2, rect) == 0);
      CHECK(rect[2] == w && rect[3] == h);
      CHECK(rect[0] == (300-w)/2 && rect[1] == (200-h)/2);
    };
    card(@"column", 80, 60);
    card(@"row", 140, 30);
    // Absolute overlays use the nearest positioned ancestor, outside the
    // flex item list. Free space is distributed to auto margins before
    // applying justification. Repeated queries must return the same boxes.
    form[@"nodes"] = @[
      node(0, -1, @"", @[@1], @[]),
      node(1, 0, @"div", @[@2, @3, @4],
        @[rule(@"display", @"flex"), rule(@"flex-direction", @"column"), rule(@"height", @"100%"),
          rule(@"position", @"relative"), rule(@"justify-content", @"center"), rule(@"gap", @"10px")]),
      node(2, 1, @"div", @[], @[rule(@"height", @"40px"), rule(@"margin-right", @"2px")]),
      node(3, 1, @"div", @[], @[rule(@"position", @"absolute"), rule(@"inset", @"8px 10px auto"),
                               rule(@"height", @"16px")]),
      node(4, 1, @"div", @[], @[rule(@"height", @"20px"), rule(@"margin-top", @"4px")])
    ];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_rect(window, 2, box) == 0 && box[1] == 63 && box[2] == 298);
    CHECK(pcc_gui_document_rect(window, 3, box) == 0 && box[0] == 10 && box[1] == 8 && box[2] == 280);
    CHECK(pcc_gui_document_rect(window, 4, box) == 0 && box[1] == 117);
    form[@"nodes"] = @[
      node(0, -1, @"", @[@1], @[]),
      node(1, 0, @"section", @[@2, @3], @[rule(@"height", @"42px"), rule(@"position", @"relative")]),
      node(2, 1, @"p", @[], @[rule(@"position",@"absolute"),rule(@"top",@"100%"),
           rule(@"height",@"12px"),rule(@"margin",@"6px 3px 0 2%"),rule(@"left",@"10px"),rule(@"right",@"20px")]),
      node(3, 1, @"p", @[], @[rule(@"position",@"absolute"),rule(@"right",@"0"),rule(@"bottom",@"0"),
           rule(@"width",@"30px"),rule(@"height",@"12px"),rule(@"margin",@"1px 3px 4px 0")])
    ];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_rect(window, 2, box) == 0 && box[0] == 16 && box[1] == 48 && box[2] == 261);
    CHECK(pcc_gui_document_rect(window, 3, box) == 0 && box[0] == 267 && box[1] == 26);
    form[@"nodes"] = @[
      node(0, -1, @"", @[@1], @[]),
      node(1, 0, @"div", @[@2, @3],
        @[rule(@"display", @"flex"), rule(@"height", @"100%"), rule(@"justify-content", @"center")]),
      node(2, 1, @"div", @[], @[rule(@"width", @"40px")]),
      node(3, 1, @"div", @[], @[rule(@"width", @"50px"), rule(@"margin-left", @"auto")])
    ];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_rect(window, 2, box) == 0 && box[0] == 0);
    CHECK(pcc_gui_document_rect(window, 3, box) == 0 && box[0] == 250);
    // Percentage translations use the border box, not the parent's width.
    // Preserve hit testing after scrolling and a repeated layout query.
    form[@"nodes"] = @[
      node(0, -1, @"", @[@1], @[]),
      node(1, 0, @"div", @[@2], @[rule(@"position", @"relative"), rule(@"height", @"100%"),
           rule(@"background-color", @"white"), rule(@"background", @"transparent")]),
      node(2, 1, @"button", @[@3], @[rule(@"position", @"absolute"), rule(@"left", @"50%"),
           rule(@"top", @"35px"), rule(@"width", @"80px"), rule(@"height", @"40px"), rule(@"overflow", @"auto"),
           rule(@"transform", @"translateX(-50%) translateY(25%)"), rule(@"background", @"transparent"),
           rule(@"background-color", @"#ff0000")]),
      node(3, 2, @"div", @[], @[rule(@"height", @"100px")])
    ];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_rect(window, 2, box) == 0 && box[0] == 110 && box[1] == 45);
    double scrollValues[4];
    CHECK(pcc_gui_document_scroll(window, 2, 2, 0, 12, scrollValues) == 0 && scrollValues[3] == 12);
    CHECK(pcc_gui_document_rect(window, 2, box) == 0 && box[0] == 110 && box[1] == 45);
    CHECK(pcc_gui_document_rect(window, 3, box) == 0 && box[0] == 110 && box[1] == 33);
    NSArray *layers = pcc_gui_document_layout_observation(window)[@"nodes"];
    CHECK([layers[0][@"background"][3] intValue] == 0 && [layers[1][@"background"][3] intValue] == 255);
    CHECK(pcc_gui_document_enable_button(window, 2) == 0);
    NSPoint translatedPoint = [view convertPoint:NSMakePoint(123, 60) toView:nil];
    [view mouseDown:mouse(NSEventTypeLeftMouseDown, translatedPoint)];
    [view mouseUp:mouse(NSEventTypeLeftMouseUp, translatedPoint)];
    CHECK(pcc_gui_document_take_click(window) == 2);
    // The nearer red layer covers blue at the overlap. A transparent
    // center keeps the original white background, even with a spread.
    form[@"nodes"] = @[
      node(0, -1, @"", @[@1], @[]),
      node(1, 0, @"div", @[@2],
           @[rule(@"height", @"100%"), rule(@"display", @"grid"), rule(@"place-items", @"center"),
             rule(@"background", @"white")]),
      node(2, 1, @"div", @[], @[rule(@"width", @"80px"), rule(@"height", @"40px"),
          rule(@"border-radius", @"6px"), rule(@"--edge", @"rgb(255, 0, 0)"),
          rule(@"box-shadow", @"0 0 0 4px var(--edge), 0 0 0 8px #0000ff, 0 0 14px 6px #000000")])
    ];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    NSBitmapImageRep *bitmap = [view bitmapImageRepForCachingDisplayInRect:view.bounds];
    [view cacheDisplayInRect:view.bounds toBitmapImageRep:bitmap];
    NSColor *(^sample)(CGFloat) = ^NSColor *(CGFloat x) {
      return [[bitmap colorAtX:(NSInteger)(x * bitmap.pixelsWide / view.bounds.size.width)
                             y:bitmap.pixelsHigh / 2] colorUsingColorSpace:NSColorSpace.sRGBColorSpace];
    };
    // Compare channel contrast across calibrated display profiles.
    CHECK(sample(108).redComponent > sample(108).blueComponent + .5);
    CHECK(sample(104).blueComponent > sample(104).redComponent + .5);
    CHECK(sample(100).redComponent < .99 && sample(100).redComponent > 0);
    CHECK(sample(150).greenComponent > .99 && sample(70).greenComponent > .99);
    CHECK(pcc_gui_document_rect(window, 2, box) == 0 && box[0] == 110 && box[2] == 80);
    // The third commit changes only an ancestor, the fourth changes only
    // the SVG content. Identical declarations must not freeze either one.
    for (int pass = 0; pass < 4; pass++) {
      NSMutableDictionary *path = [node(4, 3, @"path", @[], @[]) mutableCopy];
      path[@"attributes"] = @{@"d":@"M0 0h100v40H0z",
                              @"fill":pass == 3 ? @"#ff0000" : @"currentColor"};
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], @[rule(@"height", @"100%"), rule(@"display", @"grid"),
                                    rule(@"place-items", @"center")]),
        node(2, 1, @"section", @[@3], @[rule(@"display", @"contents"),
                                         rule(@"--side", pass < 2 ? @"40px" : @"80px"),
                                         rule(@"color", pass < 2 ? @"#ff0000" : @"#0000ff")]),
        node(3, 2, @"svg", @[@4], @[rule(@"width", @"var(--side)"), rule(@"height", @"40px")]),
        path
      ];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      CHECK(pcc_gui_document_rect(window, 3, box) == 0);
      CHECK(box[2] == (pass < 2 ? 40 : 80));
      [view cacheDisplayInRect:view.bounds toBitmapImageRep:bitmap];
      NSColor *ink = sample(150);
      CHECK(pass == 2 ? ink.blueComponent > ink.redComponent + .5
                      : ink.redComponent > ink.blueComponent + .5);
    }
    // CSS transforms affect the outer SVG, even when a reused local symbol
    // supplies its content. Negative scales reflect around the viewport center.
    for (NSString *transform in @[@"none", @"scaleX(-1)", @"scale(-1, 1) scaleY(-1)", @"scaleX(50%)"]) {
      NSMutableDictionary *svg = [node(2, 1, @"svg", @[@3], @[
        rule(@"width", @"80px"), rule(@"height", @"40px"), rule(@"transform", transform),
        rule(@"transform-origin", [transform isEqual:@"scaleX(50%)"] ? @"right center" : @"center")]) mutableCopy];
      NSMutableDictionary *use = [node(3, 2, @"use", @[], @[]) mutableCopy];
      use[@"attributes"] = @{@"href":@"#shape"};
      NSMutableDictionary *symbol = [node(4, 0, @"symbol", @[@5], @[rule(@"display", @"none")]) mutableCopy];
      symbol[@"attributes"] = @{@"id":@"shape", @"viewBox":@"0 0 80 40"};
      NSMutableDictionary *path = [node(5, 4, @"path", @[], @[]) mutableCopy];
      path[@"attributes"] = @{@"d":@"M0 0H30V40H0Z", @"fill":@"#ff0000"};
      form[@"nodes"] = @[node(0, -1, @"", @[@1,@4], @[]),
          node(1, 0, @"div", @[@2], @[rule(@"height", @"100%"), rule(@"display", @"grid"),
          rule(@"place-items", @"center"), rule(@"background", @"white")]), svg,use,symbol,path];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      PCCDocumentBox dimensions;
      CHECK(pcc_gui_document_measure(window, 2, &dimensions) == 0);
      CHECK(dimensions.client_width == 80 && dimensions.height == 40);
      [view cacheDisplayInRect:view.bounds toBitmapImageRep:bitmap];
      if ([transform isEqual:@"scaleX(50%)"]) {
        CHECK(dimensions.x == 150 && dimensions.width == 40);
        CHECK(sample(155).redComponent > sample(155).greenComponent + .5 && sample(125).greenComponent > .95);
      } else {
        CHECK(dimensions.x == 110 && dimensions.width == 80);
        BOOL reflected = ![transform isEqual:@"none"];
        CHECK((sample(125).redComponent > sample(125).greenComponent + .5) == !reflected);
        CHECK((sample(175).redComponent > sample(175).greenComponent + .5) == reflected);
      }
    }
    // A non-scaling stroke keeps its specified width under a smaller viewBox.
    for (NSString *effect in @[@"none", @"non-scaling-stroke"]) {
      NSMutableDictionary *svg = [node(2, 1, @"svg", @[@3],
          @[rule(@"width", @"40px"), rule(@"height", @"20px")]) mutableCopy];
      svg[@"attributes"] = @{@"viewBox":@"0 0 80 40", @"stroke-width":@"6"};
      NSMutableDictionary *path = [node(3, 2, @"path", @[], @[]) mutableCopy];
      path[@"attributes"] = @{@"d":@"M40 0V40", @"stroke":@"#ff0000", @"vector-effect":effect};
      form[@"nodes"] = @[node(0, -1, @"", @[@1], @[]),
          node(1, 0, @"div", @[@2], @[rule(@"height", @"100%"), rule(@"display", @"grid"),
          rule(@"place-items", @"center"), rule(@"background", @"white")]), svg, path];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      [view cacheDisplayInRect:view.bounds toBitmapImageRep:bitmap];
      CHECK(sample(150).redComponent > sample(150).greenComponent + .5);
      CHECK((sample(147.5).redComponent > sample(147.5).greenComponent + .5) == [effect isEqual:@"non-scaling-stroke"]);
    }
    NSMutableDictionary *textNode = [node(2, 1, @"", @[], @[]) mutableCopy];
    textNode[@"name"] = @"#text";
    textNode[@"text"] = @"first\nsecond";
    form[@"nodes"] = @[
      node(0, -1, @"", @[@1], @[]),
      node(1, 0, @"div", @[@2], @[rule(@"white-space", @"pre-wrap"),
                                  rule(@"line-height", @"18px"), rule(@"max-width", @"90px")]),
      textNode
    ];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_rect(window, 1, box) == 0);
    CHECK(box[2] == 90 && box[3] == 36);
    textNode[@"text"] = @"a long sentence with several words that must wrap within the same box";
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_rect(window, 1, box) == 0);
    CHECK(box[2] == 90 && box[3] > 36 && fmod(box[3], 18) == 0);
    double range[4], caret[4];
    CHECK(pcc_gui_document_text_rect(window, 2, 0, 1, range) == 0);
    CHECK(range[2] > 0 && range[3] > 0);
    CHECK(pcc_gui_document_text_rect(window, 2, 1, 1, caret) == 0);
    CHECK(caret[0] == range[0] + range[2] && caret[2] == 0 && caret[3] == range[3]);
    CHECK(pcc_gui_document_text_rect(window, 2, 1, 0, caret) == 3);
    CHECK(pcc_gui_document_text_rect(window, 2, 0, 999, caret) == 3);
    CHECK(pcc_gui_document_text_rect(window, 1, 0, 0, caret) == 3);
    CHECK(pcc_gui_document_text_rect(window, 2, 0, 52, range) == 0);
    CHECK(range[3] > 36);
    double wrapped = box[3];
    [view setFrameSize:NSMakeSize(48, 200)];
    CHECK(pcc_gui_document_rect(window, 1, box) == 0);
    CHECK(box[2] == 48 && box[3] > wrapped);
    [view setFrameSize:NSMakeSize(300, 200)];
    CHECK(pcc_gui_document_rect(window, 1, box) == 0);
    CHECK(box[2] == 90 && box[3] == wrapped);
    CHECK(pcc_gui_document_visible_text(window, 2) == 1);
    CHECK(pcc_gui_document_visible_text(window, 1) == 0);
    // Normal text wraps on the available width. The collapsed break space
    // does not shift a centered line. Keep one long word on the same line.
    textNode[@"text"] = @"word word";
    for (NSString *style in @[@"normal", @"nowrap"]) {
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"p", @[@2], @[rule(@"white-space",style), rule(@"width",@"56px"),
             rule(@"font-family",@"Menlo"), rule(@"font-size",@"16px"),
             rule(@"line-height",@"20px"), rule(@"letter-spacing", @"0.125em"), rule(@"text-align",@"center")]),
        textNode
      ];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      CHECK(pcc_gui_document_rect(window, 1, box) == 0 && box[2] == 56);
      CHECK(box[3] == ([style isEqual:@"normal"] ? 40 : 20));
      CHECK(pcc_gui_document_text_rect(window, 2, 0, 4, range) == 0);
      CHECK(pcc_gui_document_text_rect(window, 2, 5, 9, caret) == 0);
      CHECK(range[2] > 45 && range[2] < 47);
      if ([style isEqual:@"normal"]) {
        CHECK(fabs(caret[0] - range[0]) < 0.01 && fabs(caret[1] - range[1] - 20) < 0.01);
        CHECK(fabs(range[0] + range[2] / 2 - 28) < 0.01);
      } else CHECK(caret[1] == range[1]);
    }
    textNode[@"text"] = @"unbreakable";
    form[@"nodes"] = @[node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], @[rule(@"max-width",@"24px"),rule(@"line-height",@"20px")]),textNode];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_rect(window, 1, box) == 0 && box[3] == 20);
    // Visibility suppresses paint and activation without removing a box.
    // A visible child may opt back in inside a hidden ancestor.
    NSMutableDictionary *fragment = [node(3, 2, @"", @[], @[]) mutableCopy];
    fragment[@"name"] = @"#text";
    fragment[@"text"] = @"visible";
    for (NSString *visibility in @[@"inherit", @"visible", @"hidden", @"collapse"]) {
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], @[rule(@"visibility", @"hidden")]),
        node(2, 1, @"button", @[@3], @[rule(@"width", @"120px"), rule(@"height", @"24px"),
                                       rule(@"visibility", visibility)]),
        fragment
      ];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      CHECK(pcc_gui_document_rect(window, 2, box) == 0 && box[2] == 120 && box[3] == 24);
      CHECK(pcc_gui_document_text_rect(window, 3, 0, 7, range) == 0 && range[2] > 0);
      CHECK(pcc_gui_document_visible_text(window, 3) == [visibility isEqual:@"visible"]);
      CHECK(pcc_gui_document_visible_box(window, 2) == [visibility isEqual:@"visible"]);
      CHECK(pcc_gui_document_enable_button(window, 2) == 0);
      [view mouseDown:mouse(NSEventTypeLeftMouseDown,point)];
      [view mouseUp:mouse(NSEventTypeLeftMouseUp,point)];
      CHECK(pcc_gui_document_take_click(window) == ([visibility isEqual:@"visible"] ? 2 : -1));
    }
    // A non-stretching flex item uses its own line box and border. Missing
    // families must fall through, including a quoted name containing a comma.
    NSMutableDictionary *label = [node(3, 2, @"", @[], @[]) mutableCopy];
    label[@"name"] = @"#text";
    label[@"text"] = @"Reference";
    for (NSString *alignment in @[@"flex-start", @"flex-end", @"center", @"stretch"]) {
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], @[rule(@"display", @"flex"), rule(@"height", @"64px")]),
        node(2, 1, @"span", @[@3], @[rule(@"align-self", alignment), rule(@"margin-top", @"4px"),
              rule(@"font-family", @"'Uninstalled, test font', Menlo, serif"), rule(@"font-weight", @"500"),
              rule(@"font-size", @"14px"), rule(@"line-height", @"22px"), rule(@"padding", @"3px 6px"),
              rule(@"border", @"0.5px solid #33445580"), rule(@"border-radius", @"500px")]),
        label
      ];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      CHECK(pcc_gui_document_rect(window, 2, box) == 0);
      CGFloat scale = native.backingScaleFactor;
      CGFloat border = 1 / scale;
      CGFloat height = [alignment isEqual:@"stretch"] ? 60 : 28 + 2 * border;
      CGFloat top = [alignment isEqual:@"flex-end"] ? 64 - height :
                    [alignment isEqual:@"center"] ? 4 + (60 - height) / 2 : 4;
      CHECK(box[3] == height && box[1] == top);
      NSFont *regular = [NSFont fontWithName:@"Menlo-Regular" size:14];
      CHECK(regular && fabs(box[2] - (12 + 2 * border + [@"Reference" sizeWithAttributes:@{NSFontAttributeName:regular}].width)) < .01);
      NSDictionary *result = pcc_gui_document_layout_observation(window);
      NSDictionary *details = [result[@"nodes"] lastObject];
      CHECK([details[@"index"] integerValue] == 2);
      CHECK([details[@"fonts"] isEqual:@[@"Menlo-Regular"]]);
      CHECK([details[@"radius"] doubleValue] == height / 2);
      CHECK([details[@"borderWidth"] doubleValue] == border);
      CHECK(pcc_gui_document_text_rect(window, 3, 0, 1, range) == 0);
      CHECK(range[3] > 0 && fmod(range[3] * scale, 1) == 0);
      CHECK([details[@"borderColor"] isEqual:(@[@51,@68,@85,@128])]);
    }
    // Crossing screens changes the used CSS border and the intrinsic size
    // of an otherwise unchanged tree. No producer update is required.
    NSPoint savedOrigin = native.frame.origin;
    for (NSString *value in @[@"0", @"0.25", @"0.5", @"0.75", @"1", @"1.25", @"1.5", @"1.75", @"2.5"]) {
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], @[rule(@"display", @"flex"), rule(@"height", @"64px")]),
        node(2, 1, @"span", @[@3], @[rule(@"align-self", @"flex-start"), rule(@"line-height", @"20px"),
              rule(@"border", [value stringByAppendingString:@"px solid #123456"])]),
        label
      ];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      for (NSScreen *screen in NSScreen.screens) {
        NSRect area = screen.visibleFrame;
        if (NSWidth(area) < NSWidth(native.frame) || NSHeight(area) < NSHeight(native.frame)) continue;
        [native setFrameOrigin:NSMakePoint(floor(NSMidX(area) - NSWidth(native.frame) / 2),
                                           floor(NSMidY(area) - NSHeight(native.frame) / 2))];
        [native.contentView layoutSubtreeIfNeeded];
        CGFloat scale = native.backingScaleFactor;
        CHECK(scale == screen.backingScaleFactor);
        CGFloat expected = !value.doubleValue ? 0 : MAX(1, floor(value.doubleValue * scale)) / scale;
        PCCDocumentBox measured;
        CHECK(pcc_gui_document_measure(window, 2, &measured) == 0);
        CHECK(measured.height == 20 + 2 * expected);
        CHECK(fabs(measured.width - measured.client_width - 2 * expected) < .001);
        NSDictionary *details = [pcc_gui_document_layout_observation(window)[@"nodes"] lastObject];
        CHECK([details[@"borderWidth"] doubleValue] == expected);
      }
    }
    [native setFrameOrigin:savedOrigin];
    // A centered grid item rounds its intrinsic width up before placing
    // its leading edge. A fractional width must not be rounded twice.
    NSMutableDictionary *gridText = [node(3, 2, @"", @[], @[]) mutableCopy];
    gridText[@"name"] = @"#text";
    gridText[@"text"] = @"Advance";
    form[@"nodes"] = @[
      node(0, -1, @"", @[@1], @[]),
      node(1, 0, @"div", @[@2], @[rule(@"display",@"grid"),rule(@"place-items",@"center"),
                                   rule(@"height",@"100%")]),
      node(2, 1, @"p", @[@3], @[rule(@"font-family",@"Menlo"),rule(@"font-size",@"13px"),
                                 rule(@"letter-spacing",@"0.07px")]),
      gridText
    ];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_rect(window, 2, box) == 0);
    CHECK(pcc_gui_document_text_rect(window, 3, 0, 7, range) == 0);
    CGFloat gridUnits = native.backingScaleFactor * 64;
    CHECK(box[2] * gridUnits == ceil(range[2] * gridUnits));
    CHECK(box[0] * gridUnits == floor((NSWidth(view.bounds) - box[2]) * gridUnits / 2));
    // Inline fragments share the parent's shaping and line origin. Their
    // client sizes are zero, unlike a block that contains the same text.
    NSMutableDictionary *sampleText = [node(3, 2, @"", @[], @[]) mutableCopy];
    sampleText[@"name"] = @"#text";
    sampleText[@"text"] = @"Sample text 123";
    form[@"nodes"] = @[
      node(0, -1, @"", @[@1], @[]),
      node(1, 0, @"p", @[@2], @[rule(@"text-align", @"center"),rule(@"line-height",@"26px")]),
      node(2, 1, @"span", @[@3], @[rule(@"font-family",@"-apple-system"),
          rule(@"font-size",@"14px"),rule(@"font-weight",@"500")]),
      sampleText
    ];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    for (NSScreen *screen in NSScreen.screens) {
      NSRect area = screen.visibleFrame;
      if (NSWidth(area) < NSWidth(native.frame) || NSHeight(area) < NSHeight(native.frame)) continue;
      [native setFrameOrigin:NSMakePoint(floor(NSMidX(area) - NSWidth(native.frame) / 2),
                                         floor(NSMidY(area) - NSHeight(native.frame) / 2))];
      [native.contentView layoutSubtreeIfNeeded];
      PCCDocumentBox inlineBox;
      CHECK(pcc_gui_document_measure(window, 2, &inlineBox) == 0);
      CHECK(inlineBox.client_width == 0 && inlineBox.client_height == 0);
      CHECK(inlineBox.width > 0 && inlineBox.height > 0 && inlineBox.height < 26);
      CHECK(fabs(inlineBox.x + inlineBox.width / 2 - 150) < .01);
      CHECK(pcc_gui_document_text_rect(window, 3, 0, 15, range) == 0);
      CHECK(inlineBox.x == range[0] && inlineBox.y == range[1] &&
            inlineBox.width == range[2] && inlineBox.height == range[3]);
      // Compare against the unaliased variation selected on this OS.
      NSFont *system = [NSFont systemFontOfSize:14];
      NSMutableDictionary *axes = [CFBridgingRelease(CTFontCopyVariation((__bridge CTFontRef)system)) mutableCopy];
      if (axes) {
        axes[@(0x77676874)] = @500;
        NSFont *medium = [NSFont fontWithDescriptor:[system.fontDescriptor fontDescriptorByAddingAttributes:@{
          (__bridge NSString *)kCTFontVariationAttribute:axes}] size:14];
        CGFloat expectedWidth = [sampleText[@"text"] sizeWithAttributes:@{NSFontAttributeName:medium}].width;
        CHECK(fabs(expectedWidth - inlineBox.width) < 0.01);
        NSString *expectedFace;
        if (screen.backingScaleFactor > 1) {
          CGFontRef graphics = CTFontCopyGraphicsFont((__bridge CTFontRef)medium, NULL);
          expectedFace = CFBridgingRelease(CGFontCopyPostScriptName(graphics));
          CGFontRelease(graphics);
        } else expectedFace = CFBridgingRelease(CTFontCopyPostScriptName((__bridge CTFontRef)medium));
        NSArray *faces = pcc_gui_document_layout_observation(window)[@"nodes"];
        CHECK(faces.count == 2 && [faces[0][@"fonts"] isEqual:@[expectedFace]] &&
              [faces[1][@"fonts"] isEqual:@[expectedFace]]);
      }
    }
    [native setFrameOrigin:savedOrigin];
    // Omitting an alpha-zero source-over paint must not remove the box,
    // its clipping path, its four-pixel border inset or its visible child.
    for (NSString *fill in @[@"transparent", @"rgba(255, 0, 0, 0)", @"rgba(255, 0, 0, 0.5)"]) {
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], @[rule(@"height", @"100%"), rule(@"display", @"grid"),
                                     rule(@"place-items", @"center"), rule(@"background", @"white")]),
        node(2, 1, @"div", @[@3], @[rule(@"width", @"80px"), rule(@"height", @"40px"),
              rule(@"background-color", fill), rule(@"border", @"4px solid transparent"), rule(@"overflow", @"hidden")]),
        node(3, 2, @"div", @[], @[rule(@"width", @"100px"), rule(@"height", @"30px"),
                                   rule(@"background", @"#0000ff")])
      ];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      CHECK(pcc_gui_document_rect(window, 3, box) == 0 && box[0] == 114 && box[2] == 100);
      [view cacheDisplayInRect:view.bounds toBitmapImageRep:bitmap];
      CHECK([fill containsString:@"0.5"] ? sample(112).greenComponent < .92 : sample(112).greenComponent > .98);
      CHECK(sample(150).blueComponent > sample(150).redComponent + .5);
      CHECK(sample(202).greenComponent > .98);
    }
    // An opaque white child completely covers the group's backdrop.
    // Alpha on the parent must not leak its blue background into the child.
    for (NSString *alpha in @[@"0.4", @"40%"]) {
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], @[rule(@"height", @"100%"), rule(@"background", @"white")]),
        node(2, 1, @"div", @[@3], @[rule(@"display", @"grid"), rule(@"height", @"100%"),
              rule(@"place-items", @"center"), rule(@"background", @"#0000ff"), rule(@"opacity", alpha)]),
        node(3, 2, @"div", @[], @[rule(@"width", @"40px"), rule(@"height", @"40px"),
                                   rule(@"background", @"white")])
      ];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      [view cacheDisplayInRect:view.bounds toBitmapImageRep:bitmap];
      CHECK(sample(150).redComponent > .98 && sample(150).greenComponent > .98);
      CHECK(sample(80).redComponent < .9 && sample(80).blueComponent > .9);
    }
    // A point 30px along both axes from a corner center lies outside the
    // 40px circle but inside a superellipse of exponent 2^1.5.
    for (NSString *curve in @[@"round", @"superellipse(1.5)", @"superellipse(1)"]) {
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], @[rule(@"display", @"grid"), rule(@"height", @"100%"),
                                    rule(@"place-items", @"center"), rule(@"background", @"white")]),
        node(2, 1, @"div", @[], @[rule(@"width", @"100px"), rule(@"height", @"80px"),
                                  rule(@"border-radius", @"40px"), rule(@"corner-shape", curve),
                                  rule(@"background", @"#0000ff")])
      ];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      [view cacheDisplayInRect:view.bounds toBitmapImageRep:bitmap];
      NSColor *edge = [[bitmap colorAtX:floor(110 * bitmap.pixelsWide / view.bounds.size.width)
                                       y:floor(70 * bitmap.pixelsHigh / view.bounds.size.height)]
                       colorUsingColorSpace:NSColorSpace.sRGBColorSpace];
      CHECK([curve isEqual:@"superellipse(1.5)"] ? edge.redComponent < .35 : edge.redComponent > .65);
    }
    // A stable author scrollbar occupies client width without increasing
    // the outer width. Its pseudo-element style cannot leak onto the host.
    for (int pass = 0; pass < 4; ++pass) {
      NSMutableDictionary *bar = [rule(@"width", @"var(--thickness)") mutableCopy];
      bar[@"pseudo"] = @"::-webkit-scrollbar";
      NSMutableDictionary *display = [rule(@"display", pass == 2 ? @"none" : @"block") mutableCopy];
      display[@"pseudo"] = @"::-webkit-scrollbar";
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"section", @[@2], @[rule(@"width", @"160px"), rule(@"height", @"90px"),
            rule(@"overflow", @"auto"), rule(@"--thickness", @"7px"), bar, display,
            rule(@"scrollbar-gutter", pass == 1 ? @"stable both-edges" : pass == 3 ? @"auto" : @"stable")]),
        node(2, 1, @"div", @[], @[rule(@"width",@"100%"),rule(@"height",@"25px")])
      ];
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
      PCCDocumentBox measured;
      CHECK(pcc_gui_document_measure(window, 1, &measured) == 0 && measured.width == 160);
      CHECK(measured.client_width == (pass == 1 ? 146 : pass == 0 ? 153 : 160));
      CHECK(pcc_gui_document_rect(window, 2, box) == 0);
      CHECK(box[0] == (pass == 1 ? 7 : 0) && box[2] == measured.client_width);
    }
    // Glyph placement must not restart at the batch boundary. The last
    // glyphs still occupy their own measured interval after 128 advances.
    textNode[@"text"] = [@"" stringByPaddingToLength:144 withString:@"i" startingAtIndex:0];
    form[@"nodes"] = @[
      node(0, -1, @"", @[@1], @[]),
      node(1, 0, @"div", @[@2], @[rule(@"font-size", @"7px"), rule(@"line-height", @"18px"),
                                  rule(@"background", @"white"), rule(@"color", @"#0000ff")]),
      textNode
    ];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_text_rect(window, 2, 132, 143, range) == 0);
    CHECK(range[0] > 100 && range[2] > 0 && range[0] + range[2] <= view.bounds.size.width);
    [view cacheDisplayInRect:view.bounds toBitmapImageRep:bitmap];
    CGFloat rasterScale = bitmap.pixelsWide / NSWidth(view.bounds);
    BOOL foundInk = NO;
    for (NSInteger x = ceil(range[0] * rasterScale); x < floor((range[0] + range[2]) * rasterScale); ++x) {
      for (NSInteger y = 0; y < bitmap.pixelsHigh; ++y) {
        NSColor *ink = [[bitmap colorAtX:x y:y] colorUsingColorSpace:NSColorSpace.sRGBColorSpace];
        if (ink.blueComponent > ink.redComponent + .1) foundInk = YES;
      }
    }
    CHECK(foundInk);
    // A collapsed selection belongs to one connected editing host. UTF-16
    // offsets and the input method both use the painted line, including the
    // advance of the surrogate pair. An inactive document retains position.
    NSMutableDictionary *host = [node(1, 0, @"div", @[@2], @[
      rule(@"font-size", @"14px"), rule(@"line-height", @"24px"),
      rule(@"padding", @"4px 14px"), rule(@"height", @"56px"),
      rule(@"white-space", @"pre-wrap"), rule(@"caret-color", @"#3040cc")]) mutableCopy];
    host[@"attributes"] = @{@"contenteditable":@"true"};
    textNode[@"text"] = @"A🍜B";
    form[@"nodes"] = @[node(0, -1, @"", @[@1], @[]), host, textNode];
    NSMutableDictionary *selectionPoint = [@{@"host":@1, @"node":@2, @"offset":@3, @"active":@YES} mutableCopy];
    form[@"caret"] = selectionPoint;
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(pcc_gui_document_bind_events(window, 1) == 0);
    CHECK(pcc_gui_document_text_rect(window, 2, 3, 3, caret) == 0);
    NSDictionary *insertion = pcc_gui_document_layout_observation(window)[@"caret"];
    CHECK(insertion[@"attached"] == (__bridge id)kCFBooleanTrue && caret[0] > 14 && caret[3] > 0);
    CHECK([insertion[@"x"] doubleValue] == caret[0] && [insertion[@"height"] doubleValue] == caret[3]);
    CHECK([insertion[@"color"] isEqual:(@[@48, @64, @204, @255])]);
    NSRect screen = [(id<NSTextInputClient>)view firstRectForCharacterRange:NSMakeRange(3, 0)
                                                                  actualRange:NULL];
    NSRect local = [view convertRect:[native convertRectFromScreen:screen] fromView:nil];
    CHECK(fabs(NSMinX(local) - caret[0]) < .01 && fabs(NSMinY(local) - caret[1]) < .01);
    if (@available(macOS 14.0, *)) {
      CHECK([view.subviews.lastObject isKindOfClass:NSTextInsertionIndicator.class]);
      NSPoint p = [view convertPoint:NSMakePoint(caret[0] + .5, caret[1] + 1) toView:view.superview];
      CHECK([view hitTest:p] == view);
    }
    for (id bad in @[@5, @(-1), @1.5, @"3", @YES]) {
      selectionPoint[@"offset"] = bad;
      data = encode();
      CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 3);
      CHECK([pcc_gui_document_layout_observation(window)[@"caret"] isEqual:insertion]);
    }
    selectionPoint[@"offset"] = @0;
    selectionPoint[@"node"] = @1;
    selectionPoint[@"active"] = @NO;
    host[@"children"] = @[];
    form[@"nodes"] = @[node(0, -1, @"", @[@1], @[]), host];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    insertion = pcc_gui_document_layout_observation(window)[@"caret"];
    CHECK(insertion[@"attached"] == (__bridge id)kCFBooleanFalse && [insertion[@"x"] doubleValue] == 14);
    CHECK([insertion[@"height"] doubleValue] > 0);
    [form removeObjectForKey:@"caret"];
    data = encode();
    CHECK(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    CHECK(!pcc_gui_document_layout_observation(window)[@"caret"]);
    pcc_gui_metal_window_close(window);
    CHECK(pcc_gui_metal_window_is_closed(window) == 1);
    CHECK(pcc_gui_document_node_count(window) == -1);
    puts("document presentation ownership/layout passed");
    return 0;
  }
}
