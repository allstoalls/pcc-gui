#include "pcc_gui_document.h"
#import <AppKit/AppKit.h>
#include <assert.h>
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
    void *window = pcc_gui_metal_window_create("Document fixture", 300, 200);
    assert(window);
    assert(pcc_gui_metal_window_is_closed(window) == 0);
    [(__bridge NSWindow *)window orderOut:nil];
    assert(pcc_gui_metal_window_is_closed(window) == 0);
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
    assert(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    double box[4];
    assert(pcc_gui_document_rect(window, 2, box) == 0);
    assert(box[0] == 10 && box[1] == 10 && box[2] == 280 && box[3] == 20);
    assert(pcc_gui_document_rect(window, 3, box) == 0);
    assert(box[1] == 38 && box[3] == 152);
    assert(pcc_gui_document_present(window, (const uint8_t *)"{}", 2) == 3);
    assert(pcc_gui_document_node_count(window) == 4);
    NSWindow *native = (__bridge NSWindow *)window;
    NSView *view = native.contentView.subviews.lastObject;
    // Repeated measurements share a frame. Width and height changes must
    // invalidate the old layout even before the next draw.
    for (int i = 0; i < 2; ++i) {
      [view setFrameSize:NSMakeSize(440, 310)];
      PCCDocumentBox measured;
      assert(pcc_gui_document_measure(window, 2, &measured) == 0);
      assert(measured.width == 420 && measured.height == 20);
      assert(pcc_gui_document_rect(window, 3, box) == 0);
      assert(box[2] == 420 && box[3] == 262);
      [view setFrameSize:NSMakeSize(300, 200)];
      assert(pcc_gui_document_rect(window, 3, box) == 0);
      assert(box[2] == 280 && box[3] == 152);
    }
    assert(pcc_gui_document_enable_button(window, 1) != 0);
    assert(pcc_gui_document_enable_button(window, 2) == 0);
    NSPoint point = [view convertPoint:NSMakePoint(12, 12) toView:nil];
    NSEvent *(^mouse)(NSEventType,NSPoint) = ^NSEvent *(NSEventType kind, NSPoint location) {
      return [NSEvent mouseEventWithType:kind location:location modifierFlags:0 timestamp:0
                           windowNumber:native.windowNumber context:nil eventNumber:0 clickCount:1 pressure:1];
    };
    [view mouseDown:mouse(NSEventTypeLeftMouseDown,point)];
    [view mouseUp:mouse(NSEventTypeLeftMouseUp,NSMakePoint(-1,-1))];
    assert(pcc_gui_document_take_click(window) == -1);
    [view mouseDown:mouse(NSEventTypeLeftMouseDown,point)];
    [view mouseUp:mouse(NSEventTypeLeftMouseUp,point)];
    assert(pcc_gui_document_take_click(window) == 2);
    assert(pcc_gui_document_take_click(window) == -1);
    [view mouseDown:mouse(NSEventTypeLeftMouseDown,point)];
    [view mouseUp:mouse(NSEventTypeLeftMouseUp,point)];
    assert(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    assert(pcc_gui_document_take_click(window) == -1);
    NSMutableArray *withInput = [nodes mutableCopy];
    NSMutableDictionary *fieldNode = [node(3, 1, @"input", @[], @[rule(@"flex", @"1")]) mutableCopy];
    fieldNode[@"attributes"] = @{@"type":@"password", @"id":@"pw", @"placeholder":@"Test"};
    withInput[3] = fieldNode;
    NSMutableDictionary *form = [input mutableCopy];
    form[@"nodes"] = withInput;
    NSData *(^encode)(void) = ^{ return [NSJSONSerialization dataWithJSONObject:form options:0 error:nil]; };
    data = encode();
    assert(pcc_gui_document_present_with_password(window, data.bytes, data.length, 2) == 3);
    assert(pcc_gui_document_present_with_password(window, data.bytes, data.length, 3) == 0);
    NSSecureTextField *field = (NSSecureTextField *)view.subviews.lastObject;
    assert([field isKindOfClass:NSSecureTextField.class]);
    assert([native makeFirstResponder:field] && field.currentEditor);
    [(NSTextView *)field.currentEditor insertText:@"test" replacementRange:NSMakeRange(0, 0)];
    uint8_t edit[8];
    uint32_t count = 0;
    assert(pcc_gui_document_take_password_edit(window, edit, 7, &count) == -1);
    assert(pcc_gui_document_take_password_edit(window, edit, 8, &count) == 3);
    assert(count == 8 && memcmp(edit, "t\0e\0s\0t\0", 8) == 0);
    assert(pcc_gui_document_take_password_edit(window, edit, 8, &count) == -1);
    assert(pcc_gui_document_present_with_password(window, data.bytes, data.length, 3) == 0);
    assert(field.currentEditor && [field.currentEditor.string isEqual:@"test"]);
    fieldNode[@"attributes"] = @{@"type":@"password", @"id":@"pw", @"disabled":@""};
    data = encode();
    assert(pcc_gui_document_present_with_password(window, data.bytes, data.length, 3) == 0);
    assert(!field.superview && !field.stringValue.length);
    void (^grid)(NSArray *, double, double) = ^(NSArray *rules, double x, double y) {
      NSArray *base = @[rule(@"display", @"grid"), rule(@"height", @"100%")];
      form[@"nodes"] = @[
        node(0, -1, @"", @[@1], @[]),
        node(1, 0, @"div", @[@2], [base arrayByAddingObjectsFromArray:rules]),
        node(2, 1, @"button", @[], @[rule(@"width", @"80px"), rule(@"height", @"40px")])
      ];
      NSData *frame = encode();
      assert(pcc_gui_document_present(window, frame.bytes, frame.length) == 0);
      double rect[4];
      assert(pcc_gui_document_rect(window, 2, rect) == 0);
      assert(rect[0] == x && rect[1] == y && rect[2] == 80 && rect[3] == 40);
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
      assert(pcc_gui_document_present(window, frame.bytes, frame.length) == 0);
      double rect[4];
      assert(pcc_gui_document_rect(window, 2, rect) == 0);
      assert(rect[2] == w && rect[3] == h);
      assert(rect[0] == (300-w)/2 && rect[1] == (200-h)/2);
    };
    card(@"column", 80, 60);
    card(@"row", 140, 30);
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
    assert(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    assert(pcc_gui_document_rect(window, 1, box) == 0);
    assert(box[2] == 90 && box[3] == 36);
    textNode[@"text"] = @"a long sentence with several words that must wrap within the same box";
    data = encode();
    assert(pcc_gui_document_present(window, data.bytes, data.length) == 0);
    assert(pcc_gui_document_rect(window, 1, box) == 0);
    assert(box[2] == 90 && box[3] > 36 && fmod(box[3], 18) == 0);
    double range[4], caret[4];
    assert(pcc_gui_document_text_rect(window, 2, 0, 1, range) == 0);
    assert(range[2] > 0 && range[3] > 0);
    assert(pcc_gui_document_text_rect(window, 2, 1, 1, caret) == 0);
    assert(caret[0] == range[0] + range[2] && caret[2] == 0 && caret[3] == range[3]);
    assert(pcc_gui_document_text_rect(window, 2, 1, 0, caret) == 3);
    assert(pcc_gui_document_text_rect(window, 2, 0, 999, caret) == 3);
    assert(pcc_gui_document_text_rect(window, 1, 0, 0, caret) == 3);
    assert(pcc_gui_document_text_rect(window, 2, 0, 52, range) == 0);
    assert(range[3] > 36);
    double wrapped = box[3];
    [view setFrameSize:NSMakeSize(48, 200)];
    assert(pcc_gui_document_rect(window, 1, box) == 0);
    assert(box[2] == 48 && box[3] > wrapped);
    [view setFrameSize:NSMakeSize(300, 200)];
    assert(pcc_gui_document_rect(window, 1, box) == 0);
    assert(box[2] == 90 && box[3] == wrapped);
    pcc_gui_metal_window_close(window);
    assert(pcc_gui_metal_window_is_closed(window) == 1);
    assert(pcc_gui_document_node_count(window) == -1);
    puts("document presentation ownership/layout passed");
    return 0;
  }
}
