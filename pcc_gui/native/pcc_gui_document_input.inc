// Methods of PCCDocumentView. AppKit owns keyboard layout and marked text.
// Only committed edits go to the producer. The document still owns every
// visible control, selection, command and resulting display update.
- (BOOL)acceptsFirstResponder {
  return self.actions != nil;
}
- (BOOL)canActivate:(PCCDocumentNode *)node {
  NSDictionary *attrs = node.source[@"attributes"];
  if (node.hidden || pcc_doc_fully_clipped(node) || NSIsEmptyRect(node.frame) || attrs[@"disabled"] ||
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
  BOOL inside = NSPointInRect(point, node.frame);
  if (!inside && ([node.style[@"overflow"] isEqual:@"hidden"] ||
                  [node.style[@"overflow"] isEqual:@"clip"])) return -1;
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
  NSRect rect = pcc_doc_inner(self.nodes[self.editable]);
  rect.size = NSMakeSize(1, self.nodes[self.editable].lineHeight);
  return [self.window convertRectToScreen:[self convertRect:rect toView:nil]];
}
- (NSUInteger)characterIndexForPoint:(NSPoint)point { return NSNotFound; }
