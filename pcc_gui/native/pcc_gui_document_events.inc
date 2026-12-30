// Input and geometry share one pipe. The renderer explicitly yields the pipe
// for a single input packet after completing all synchronous layout requests.
// Check the event returned by the live view before forwarding a scripted
// input. A pending pointer action can name the same node as an insertion.
// Compare code units in place. Do not write user text into diagnostics.
static BOOL pcc_doc_exercise_packet(NSDictionary *step, uint32_t kind,
                                    const uint8_t *payload, uint32_t bytes) {
  NSString *action = step[@"action"];
  if ([action isEqual:@"click"]) return kind == PCCDocumentActivate && bytes == 7 * sizeof(uint32_t);
  if ([action isEqual:@"enter"]) return kind == PCCDocumentEnter && !bytes;
  if ([action isEqual:@"backspace"]) return kind == PCCDocumentBackspace && !bytes;
  if (![action isEqual:@"insert"] || kind != PCCDocumentInsert) return NO;
  NSString *expected = step[@"text"];
  if (!expected.length || bytes != expected.length * 2) return NO;
  for (NSUInteger i = 0; i < expected.length; ++i) {
    unichar value = payload[2*i] | (payload[2*i+1] << 8);
    if (value != [expected characterAtIndex:i]) return NO;
  }
  return YES;
}
@interface PCCDocumentEventPump : NSObject
@property BOOL ready, acknowledged, closed, focused, once;
@property uint32_t generation;
@property NSInteger focus;
@property NSInteger expectedTarget;
@property NSUInteger delivered, step, retries;
@property NSTimeInterval deadline, launchedAt, firstReady;
@property uint32_t firstGeneration;
@property NSMutableArray<NSNumber *> *completedAt;
@property NSArray *exercise;
@property NSString *receipt;
@end
@implementation PCCDocumentEventPump
- (BOOL)accept:(NSData *)line handle:(void *)handle generation:(uint32_t)generation {
  if (self.ready || self.closed || !generation) return NO;
  NSString *message = [[NSString alloc] initWithData:line encoding:NSUTF8StringEncoding];
  NSScanner *scan = [NSScanner scannerWithString:message];
  NSInteger current, focus;
  if (![scan scanString:@"T2_BROWSER_READY " intoString:nil] ||
      ![scan scanInteger:&current] || ![scan scanInteger:&focus] || !scan.isAtEnd ||
      current != generation || pcc_gui_document_bind_events(handle, focus)) return NO;
  self.generation = generation;
  self.focus = focus;
  if (!self.acknowledged && self.receipt) {
    self.firstReady = NSProcessInfo.processInfo.systemUptime - self.launchedAt;
    self.firstGeneration = generation;
    self.completedAt = [NSMutableArray array];
  }
  self.acknowledged = YES;
  self.ready = YES;
  return YES;
}
- (void)record {
  if (!self.receipt) return;
  NSDictionary *row = @{@"generation":@(self.generation), @"focused_node":@(self.focus),
                         @"events":@(self.delivered), @"steps":@(self.step),
                         @"first_ready_seconds":@(self.firstReady),
                         @"first_ready_generation":@(self.firstGeneration),
                         @"step_seconds":self.completedAt ?: @[],
                         @"interactive":@(self.acknowledged), @"closed":@(self.closed)};
  [[NSJSONSerialization dataWithJSONObject:row options:0 error:nil]
      writeToFile:[self.receipt stringByAppendingString:@".events.json"] atomically:YES];
}
// Exercise a real AppKit hit or text insertion. Waiting assertions read
// committed DOM text only. They cannot invoke renderer actions by index.
- (NSInteger)exerciseStep:(NSWindow *)window document:(NSDictionary *)document {
  NSDictionary *step = self.exercise[self.step];
  if (![step isKindOfClass:NSDictionary.class]) return -1;
  NSString *action = step[@"action"];
  self.expectedTarget = self.focus;
  // A control can reappear disabled after an operation. Waiting for
  // its visible box must never send a click or depend on enabled state.
  if ([action isEqual:@"wait-element"]) {
    NSString *key = step[@"attribute"], *value = step[@"value"];
    if (![key isKindOfClass:NSString.class] || !key.length ||
        ![value isKindOfClass:NSString.class]) return -1;
    for (NSDictionary *node in document[@"nodes"]) {
      if ([node[@"attributes"][key] isEqual:value] &&
          pcc_gui_document_visible_box((__bridge void *)window, [node[@"index"] integerValue]))
        return 2;
    }
    return 0;
  }
  if ([action isEqual:@"wait"]) {
    if (![step[@"text"] isKindOfClass:NSString.class] || ![step[@"text"] length]) return -1;
    NSString *key = step[@"attribute"], *value = step[@"value"];
    if ((key || value) && (![key isKindOfClass:NSString.class] || !key.length ||
                           ![value isKindOfClass:NSString.class])) return -1;
    NSArray *nodes = document[@"nodes"];
    for (NSDictionary *node in nodes) {
      if (![node[@"name"] isEqual:@"#text"] || ![node[@"text"] isEqual:step[@"text"]]) continue;
      NSInteger parent = [node[@"parent"] integerValue];
      // Require the text's own painted line to intersect the window. A
      // visible container can have off-screen or unpainted text children.
      if (!pcc_gui_document_visible_text((__bridge void *)window, [node[@"index"] integerValue]))
        continue;
      BOOL matched = !key;
      for (NSUInteger depth = 0; parent > 0 && parent < (NSInteger)nodes.count && depth < nodes.count; ++depth) {
        NSDictionary *ancestor = nodes[parent];
        if (ancestor[@"attributes"][@"hidden"] || [ancestor[@"tag"] isEqual:@"style"] ||
            [ancestor[@"tag"] isEqual:@"script"]) { matched = NO; break; }
        if (key && [ancestor[@"attributes"][key] isEqual:value]) matched = YES;
        parent = [ancestor[@"parent"] integerValue];
      }
      if (matched && parent == 0) return 2;
    }
    return 0;
  }
  if ([action isEqual:@"insert"]) {
    NSString *text = step[@"text"];
    if (![text isKindOfClass:NSString.class] || !text.length || text.length > 4096) return -1;
    if (self.focus < 0 || ![window.firstResponder conformsToProtocol:@protocol(NSTextInputClient)]) return 0;
    [(id<NSTextInputClient>)window.firstResponder insertText:text replacementRange:NSMakeRange(NSNotFound, 0)];
    return 1;
  }
  if ([action isEqual:@"enter"] || [action isEqual:@"backspace"]) {
    if (self.focus < 0 || ![window.firstResponder conformsToProtocol:@protocol(NSTextInputClient)]) return 0;
    BOOL enter = [action isEqual:@"enter"];
    NSString *key = enter ? @"\r" : @"\177";
    NSEvent *event = [NSEvent keyEventWithType:NSEventTypeKeyDown location:NSZeroPoint
        modifierFlags:0 timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:window.windowNumber
        context:nil characters:key charactersIgnoringModifiers:key isARepeat:NO keyCode:enter ? 36 : 51];
    [window.firstResponder keyDown:event];
    return 1;
  }
  if (![action isEqual:@"click"] || ![step[@"attribute"] isKindOfClass:NSString.class] ||
      ![step[@"value"] isKindOfClass:NSString.class]) return -1;
  for (NSDictionary *node in document[@"nodes"]) {
    NSDictionary *attrs = node[@"attributes"];
    if (![attrs[step[@"attribute"]] isEqual:step[@"value"]] || attrs[@"disabled"] ||
        [attrs[@"aria-disabled"] isEqual:@"true"] || [attrs[@"contenteditable"] isEqual:@"false"]) continue;
    PCCDocumentBox box;
    if (pcc_gui_document_measure((__bridge void *)window, [node[@"index"] integerValue], &box) ||
        box.width <= 0 || box.height <= 0) continue;
    NSPoint p = NSMakePoint(box.x + box.width / 2,
                            NSHeight(window.contentView.bounds) - (box.y + box.height / 2));
    NSView *hit = [window.contentView hitTest:p];
    if (!hit) continue;
    self.expectedTarget = [node[@"index"] integerValue];
    NSPoint location = [window.contentView convertPoint:p toView:nil];
    for (NSNumber *type in @[@(NSEventTypeLeftMouseDown), @(NSEventTypeLeftMouseUp)]) {
      NSEvent *event = [NSEvent mouseEventWithType:type.unsignedIntegerValue location:location modifierFlags:0
          timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:window.windowNumber context:nil
          eventNumber:0 clickCount:1 pressure:1];
      if (event.type == NSEventTypeLeftMouseDown) [hit mouseDown:event];
      else [hit mouseUp:event];
    }
    return 1;
  }
  return 0;
}
- (BOOL)advance:(NSWindow *)window document:(NSDictionary *)document channel:(NSFileHandle *)channel {
  if (!self.ready) return YES;
  NSTimeInterval now = NSProcessInfo.processInfo.systemUptime;
  uint8_t text[8192];
  uint32_t bytes = 0, kind = PCCDocumentTick;
  int64_t index = 0;
  if (self.focused != window.keyWindow) {
    self.focused = window.keyWindow;
    kind = self.focused ? PCCDocumentFocus : PCCDocumentBlur;
  } else {
    BOOL expect = NO;
    if (self.once && self.step < self.exercise.count) {
      if (now < self.deadline) return YES;
      NSInteger result = [self exerciseStep:window document:document];
      if (result < 0 || ++self.retries > 160) return NO;
      if (result > 0) {
        self.retries = 0;
        self.step++;
        [self.completedAt addObject:@(NSProcessInfo.processInfo.systemUptime - self.launchedAt)];
        expect = result == 1;
      }
    }
    if (self.once && !expect && self.step == self.exercise.count) {
      self.closed = YES;
      kind = PCCDocumentClose;
    } else {
      if (!self.once || expect)
        index = pcc_gui_document_take_event((__bridge void *)window, &kind, text, sizeof(text), &bytes);
      if (expect && (index < 0 || index != self.expectedTarget ||
          !pcc_doc_exercise_packet(self.exercise[self.step - 1], kind, text, bytes))) {
        for (uint32_t i = 0; i < bytes; ++i) ((volatile uint8_t *)text)[i] = 0;
        return NO;
      }
      if (index < 0) index = 0;
      if (kind == PCCDocumentTick && now < self.deadline) return YES;
      if (kind != PCCDocumentTick) self.delivered++;
    }
  }
  uint32_t header[] = {CFSwapInt32HostToLittle(self.generation), CFSwapInt32HostToLittle(kind),
                       CFSwapInt32HostToLittle((uint32_t)index), CFSwapInt32HostToLittle(bytes)};
  NSMutableData *packet = [NSMutableData dataWithBytes:header length:sizeof(header)];
  if (bytes) [packet appendBytes:text length:bytes];
  self.ready = NO;
  self.deadline = now + (kind == PCCDocumentTick ? 0.18 : 0.0);
  if (kind != PCCDocumentTick || !self.delivered) [self record];
  BOOL sent = [channel writeData:packet error:nil];
  if (bytes) {
    [packet resetBytesInRange:NSMakeRange(sizeof(header), bytes)];
    for (uint32_t i = 0; i < bytes; ++i) ((volatile uint8_t *)text)[i] = 0;
  }
  return sent;
}
@end
