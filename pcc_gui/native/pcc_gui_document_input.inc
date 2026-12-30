// Methods of PCCDocumentView. AppKit owns keyboard layout and marked text.
// Only committed edits go to the producer. The document still owns every
// visible control, selection, command and resulting display update.
- (BOOL)acceptsFirstResponder {
  return self.actions != nil;
}
- (BOOL)canActivate:(PCCDocumentNode *)node {
  NSDictionary *attrs = node.source[@"attributes"];
  if (node.hidden || node.invisible || pcc_doc_fully_clipped(node) || NSIsEmptyRect(node.frame) || attrs[@"disabled"] ||
      attrs[@"hidden"] || [attrs[@"aria-disabled"] isEqual:@"true"] ||
      [node.style[@"pointer-events"] isEqual:@"none"]) return NO;
  NSString *edit = [attrs[@"contenteditable"] lowercaseString];
  return [node.source[@"tag"] isEqual:@"button"] || [attrs[@"role"] isEqual:@"button"] ||
         [edit isEqual:@"true"] || [edit isEqual:@""] || [edit isEqual:@"plaintext-only"];
}
- (BOOL)canEdit:(NSInteger)index {
  if (index < 0 || index >= (NSInteger)self.nodes.count) return NO;
  PCCDocumentNode *node = self.nodes[index];
  NSString *value = [node.source[@"attributes"][@"contenteditable"] lowercaseString];
  return [self canActivate:node] &&
      ([value isEqual:@"true"] || [value isEqual:@""] || [value isEqual:@"plaintext-only"]);
}
- (NSInteger)hitAction:(PCCDocumentNode *)node point:(NSPoint)point {
  if (node.hidden || pcc_doc_fully_clipped(node) || node.source[@"attributes"][@"hidden"] ||
      [node.style[@"pointer-events"] isEqual:@"none"]) return -1;
  BOOL inside = NSPointInRect(point, pcc_doc_painted_frame(node));
  if (!inside && (pcc_doc_clips(node, YES) || pcc_doc_clips(node, NO))) return -1;
  for (PCCDocumentNode *child in node.children.reverseObjectEnumerator) {
    NSInteger hit = [self hitAction:child point:point];
    if (hit >= 0) return hit;
  }
  return inside && [self canActivate:node] ? [node.source[@"index"] integerValue] : -1;
}
- (NSInteger)actionAtEvent:(NSEvent *)event {
  NSPoint point = [self convertPoint:event.locationInWindow fromView:nil];
  if (!self.nodes.count || !NSPointInRect(point, self.bounds)) return -1;
  pcc_doc_layout(self.nodes[0], self.bounds);
  return [self hitAction:self.nodes[0] point:point];
}
- (void)setEditingNode:(NSInteger)index {
  if (self.editable == index) return;
  [self unmarkText];
  self.editable = index;
  [self.inputContext invalidateCharacterCoordinates];
}
- (void)queuePointer:(NSEvent *)event node:(NSInteger)index {
  if (self.actions.count >= 256) { NSBeep(); return; }
  PCCDocumentNode *node = self.nodes[index];
  NSPoint client = [self convertPoint:event.locationInWindow fromView:nil];
  NSPoint screen = [self.window convertPointToScreen:event.locationInWindow];
  NSUInteger flags = event.modifierFlags;
  int32_t mask = ((flags & NSEventModifierFlagShift) ? 1 : 0) |
      ((flags & NSEventModifierFlagControl) ? 2 : 0) |
      ((flags & NSEventModifierFlagOption) ? 4 : 0) |
      ((flags & NSEventModifierFlagCommand) ? 8 : 0);
  int32_t values[] = {(int32_t)floor(client.x), (int32_t)floor(client.y),
      (int32_t)floor(screen.x), (int32_t)floor(NSMaxY(NSScreen.screens.firstObject.frame) - screen.y),
      (int32_t)round(client.x - NSMinX(node.frame)), (int32_t)round(client.y - NSMinY(node.frame)), mask};
  uint32_t words[7];
  for (int i = 0; i < 7; ++i) words[i] = CFSwapInt32HostToLittle((uint32_t)values[i]);
  [self.actions addObject:@{@"index":@(index), @"kind":@(PCCDocumentActivate),
      @"pointer":[NSData dataWithBytes:words length:sizeof(words)], @"frame":[NSValue valueWithRect:node.frame],
      @"tag":node.source[@"tag"], @"id":node.source[@"attributes"][@"id"] ?: @""}];
}
- (void)queueAction:(uint32_t)kind node:(NSInteger)index text:(NSString *)text {
  if (!self.actions || index < 0 || index >= (NSInteger)self.nodes.count ||
      (kind != PCCDocumentActivate && ![self canEdit:index])) return;
  NSDictionary *source = self.nodes[index].source;
  if (text.length > 4096) { NSBeep(); return; }
  NSDictionary *last = self.actions.lastObject;
  if (kind == PCCDocumentInsert && [last[@"kind"] unsignedIntValue] == kind &&
      [last[@"index"] integerValue] == index && [last[@"text"] length] + text.length <= 4096 &&
      [last[@"tag"] isEqual:source[@"tag"]] && [last[@"id"] isEqual:source[@"attributes"][@"id"] ?: @""]) {
    text = [last[@"text"] stringByAppendingString:text];
    [self.actions removeLastObject];
  }
  if (self.actions.count >= 256) { NSBeep(); return; }
  [self.actions addObject:@{@"index":@(index), @"kind":@(kind), @"text":[text copy],
      @"tag":source[@"tag"], @"id":source[@"attributes"][@"id"] ?: @""}];
}
// Measure the insertion point with the same line and glyph metrics as
// painting. An empty editing host has a line box but no text range.
- (NSRect)insertionRect {
  if (!self.caret || !self.window) return NSZeroRect;
  NSInteger host = [self.caret[@"host"] integerValue], at = [self.caret[@"node"] integerValue];
  if (![self canEdit:host]) return NSZeroRect;
  NSUInteger offset = [self.caret[@"offset"] unsignedIntegerValue];
  PCCDocumentNode *subject = self.nodes[at];
  if (subject.hidden || subject.invisible || subject.opacity <= 0) return NSZeroRect;
  // For an element boundary prefer the first following text run, or
  // the end of the preceding one if the selection follows the last child.
  if (![subject.source[@"name"] isEqual:@"#text"] && [subject.source[@"children"] count]) {
    NSArray *children = subject.source[@"children"];
    BOOL after = offset == children.count;
    NSInteger next = [children[after ? offset - 1 : offset] integerValue];
    while ([self.nodes[next].source[@"children"] count]) {
      NSArray *inside = self.nodes[next].source[@"children"];
      next = [(after ? inside.lastObject : inside.firstObject) integerValue];
    }
    if ([self.nodes[next].source[@"name"] isEqual:@"#text"]) {
      at = next;
      subject = self.nodes[at];
      offset = after ? [subject.source[@"text"] length] : 0;
    }
  }
  NSRect rect;
  if ([subject.source[@"name"] isEqual:@"#text"] && [subject.source[@"text"] length]) {
    double b[4];
    if (pcc_gui_document_text_rect((__bridge void *)self.window, at, (uint32_t)offset,
                                   (uint32_t)offset, b) || b[3] <= 0) return NSZeroRect;
    rect = NSMakeRect(b[0], b[1], 1, b[3]);
  } else {
    PCCDocumentNode *line = subject;
    while (NSIsEmptyRect(line.frame) && line != self.nodes[host])
      line = self.nodes[[line.source[@"parent"] unsignedIntegerValue]];
    if (NSIsEmptyRect(line.frame)) return NSZeroRect;
    NSRect content = pcc_doc_inner(line);
    NSFont *font = pcc_doc_font(line);
    PCCDocumentLine m = pcc_doc_line_metrics(NSMinY(content), line.lineHeight,
                              self.window.backingScaleFactor, font.ascender, -font.descender);
    CGFloat x = NSMinX(content);
    if ([line.style[@"text-align"] isEqual:@"center"]) x = NSMidX(content);
    if ([line.style[@"text-align"] isEqual:@"right"]) x = NSMaxX(content) - 1;
    rect = NSMakeRect(x, m.top, 1, m.height);
  }
  for (NSInteger i = at; i > 0; i = [self.nodes[i].source[@"parent"] integerValue]) {
    PCCDocumentNode *n = self.nodes[i];
    if (n.hidden || n.opacity <= 0 || pcc_doc_fully_clipped(n) ||
        [[n.source[@"attributes"][@"contenteditable"] lowercaseString] isEqual:@"false"]) return NSZeroRect;
    if (n.hasLayout && (pcc_doc_clips(n, YES) || pcc_doc_clips(n, NO)))
      rect = NSIntersectionRect(rect, n.frame);
  }
  return NSIntersectionRect(rect, self.bounds);
}
- (NSColor *)insertionColor {
  PCCDocumentNode *node = self.nodes[[self.caret[@"node"] unsignedIntegerValue]];
  NSString *ink = node.style[@"caret-color"];
  if (!ink.length || [@[@"auto", @"currentcolor", @"initial", @"unset"] containsObject:ink.lowercaseString])
    ink = node.style[@"color"] ?: @"black";
  NSColor *color = pcc_doc_color(ink);
  return [color colorWithAlphaComponent:color.alphaComponent * node.opacity];
}
- (void)positionInsertion {
  NSRect r = [self insertionRect];
  if (!NSEqualRects(self.caretRect, r)) {
    self.caretRect = r;
    [self.inputContext invalidateCharacterCoordinates];
  }
  if (NSIsEmptyRect(r) || ![self.caret[@"active"] boolValue]) {
    [self.insertion removeFromSuperview];
    self.insertion = nil;
    return;
  }
  if (@available(macOS 14.0, *)) {
    NSTextInsertionIndicator *indicator = (NSTextInsertionIndicator *)self.insertion;
    if (!indicator) {
      indicator = [[NSTextInsertionIndicator alloc] initWithFrame:r];
      indicator.displayMode = NSTextInsertionIndicatorDisplayModeAutomatic;
      self.insertion = indicator;
      [self addSubview:indicator];
    }
    indicator.color = [self insertionColor];
  } else {
    if (!self.insertion) {
      self.insertion = [[NSView alloc] initWithFrame:r];
      self.insertion.wantsLayer = YES;
      [self addSubview:self.insertion];
    }
    self.insertion.layer.backgroundColor = [self insertionColor].CGColor;
  }
  if (!NSEqualRects(self.insertion.frame, r)) self.insertion.frame = r;
}
- (NSView *)hitTest:(NSPoint)point {
  NSView *hit = [super hitTest:point];
  return self.insertion && [hit isDescendantOf:self.insertion] ? self : hit;
}
- (void)keyDown:(NSEvent *)event {
  if (!self.actions || ![self canEdit:self.editable]) {
    [super keyDown:event];
    return;
  }
  [self interpretKeyEvents:@[event]];
}
- (BOOL)performKeyEquivalent:(NSEvent *)event {
  if ((event.modifierFlags & NSEventModifierFlagDeviceIndependentFlagsMask) == NSEventModifierFlagCommand &&
      [event.charactersIgnoringModifiers isEqual:@"v"] && self.window.firstResponder == self &&
      [self canEdit:self.editable]) {
    [self paste:nil];
    return YES;
  }
  return [super performKeyEquivalent:event];
}
- (void)paste:(id)sender {
  if (!self.actions || ![self canEdit:self.editable]) return;
  NSString *text = [NSPasteboard.generalPasteboard stringForType:NSPasteboardTypeString];
  if (text.length) [self insertText:text replacementRange:NSMakeRange(NSNotFound, 0)];
}
- (void)deleteBackward:(id)sender {
  [self queueAction:PCCDocumentBackspace node:self.editable text:@""];
}
- (void)insertNewline:(id)sender {
  uint32_t kind = (NSApp.currentEvent.modifierFlags & NSEventModifierFlagShift)
                     ? PCCDocumentLineBreak : PCCDocumentEnter;
  [self queueAction:kind node:self.editable text:@""];
}
- (void)insertLineBreak:(id)sender {
  [self queueAction:PCCDocumentLineBreak node:self.editable text:@""];
}
- (void)insertText:(id)value replacementRange:(NSRange)range {
  NSString *text = [value isKindOfClass:NSAttributedString.class] ? [value string] : value;
  if (range.location != NSNotFound && range.length && !NSEqualRanges(range, self.markedRange)) {
    NSBeep();
    return;
  }
  [self unmarkText];
  if (text.length) [self queueAction:PCCDocumentInsert node:self.editable text:text];
}
- (void)setMarkedText:(id)value selectedRange:(NSRange)selection replacementRange:(NSRange)range {
  NSString *text = [value isKindOfClass:NSAttributedString.class] ? [value string] : value;
  if (![self canEdit:self.editable] || text.length > 4096) return;
  self.marked = [text copy];
  self.markedSelection = NSIntersectionRange(selection, NSMakeRange(0, text.length));
}
- (void)unmarkText {
  self.marked = nil;
  self.markedSelection = NSMakeRange(0, 0);
}
- (BOOL)hasMarkedText { return self.marked.length > 0; }
- (NSRange)markedRange {
  return NSMakeRange(self.hasMarkedText ? 0 : NSNotFound, self.marked.length);
}
- (NSRange)selectedRange { return self.markedSelection; }
- (NSArray *)validAttributesForMarkedText { return @[]; }
- (NSAttributedString *)attributedSubstringForProposedRange:(NSRange)range actualRange:(NSRangePointer)actual {
  if (!self.marked || range.location > self.marked.length) return nil;
  NSRange result = NSIntersectionRange(range, self.markedRange);
  if (actual) *actual = result;
  return [[NSAttributedString alloc] initWithString:[self.marked substringWithRange:result]];
}
- (NSRect)firstRectForCharacterRange:(NSRange)range actualRange:(NSRangePointer)actual {
  if (![self canEdit:self.editable]) return NSZeroRect;
  if (actual) *actual = self.selectedRange;
  NSRect rect = self.caretRect;
  if (NSIsEmptyRect(rect) || [self.caret[@"host"] integerValue] != self.editable) {
    rect = pcc_doc_inner(self.nodes[self.editable]);
    rect.size = NSMakeSize(1, self.nodes[self.editable].lineHeight);
  }
  return [self.window convertRectToScreen:[self convertRect:rect toView:nil]];
}
- (NSUInteger)characterIndexForPoint:(NSPoint)point { return NSNotFound; }
