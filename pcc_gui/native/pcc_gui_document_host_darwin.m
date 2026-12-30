// Generic host for an original-source translated renderer. No JS/Python engine.
#include "pcc_gui_document.h"
#ifndef PCC_DOCUMENT_DEFAULT_STATUS
#define PCC_DOCUMENT_DEFAULT_STATUS @"Document ready"
#endif
#ifndef PCC_DOCUMENT_DEFAULT_OPENING
#define PCC_DOCUMENT_DEFAULT_OPENING @"Opening document…"
#endif
#import <AppKit/AppKit.h>
#import <CoreText/CoreText.h>
#include <signal.h>
#include <unistd.h>
#include "pcc_gui_document_events.inc"
extern void *pcc_gui_metal_window_create(const char *, int64_t, int64_t);
extern int64_t pcc_gui_metal_window_show(void *);
extern int64_t pcc_gui_metal_run_loop_pump(void);
extern int64_t pcc_gui_metal_window_is_closed(void *);
extern int64_t pcc_gui_metal_window_close(void *);
extern int64_t pcc_gui_metal_window_capture(void *, const char *);
// Keep the real title-bar buttons and their key equivalents. AppKit lays
// them out again when a window changes screens, size or fullscreen state.
static NSArray *buttonOrigin(NSWindow *window) {
  NSButton *close = [window standardWindowButton:NSWindowCloseButton];
  if (!close) return @[];
  NSRect rect = [close convertRect:close.bounds toView:window.contentView];
  return @[@(NSMinX(rect)), @(NSHeight(window.contentView.bounds) - NSMaxY(rect))];
}

static void positionControls(NSWindow *window, NSArray *position) {
  if (!position || (window.styleMask & NSWindowStyleMaskFullScreen)) return;
  NSButton *close = [window standardWindowButton:NSWindowCloseButton];
  if (!close.superview) return;
  CGFloat y = [position[1] doubleValue];
  // Expand the transparent title-bar container to contain the requested
  // vertical inset. Its top edge stays attached to the window.
  NSView *bar = close.superview.superview;
  if (bar && bar != window.contentView && bar.superview) {
    CGFloat height = 2 * y + NSHeight(close.frame);
    NSRect frame = bar.frame;
    if (height > NSHeight(frame)) {
      frame.origin.y = NSMaxY(frame) - height;
      frame.size.height = height;
      bar.frame = frame;
    }
  }
  NSArray *origin = buttonOrigin(window);
  CGFloat dx = [position[0] doubleValue] - [origin[0] doubleValue];
  CGFloat dy = [origin[1] doubleValue] - y;
  if (dx == 0 && dy == 0) return;
  for (NSWindowButton kind = NSWindowCloseButton; kind <= NSWindowZoomButton; ++kind) {
    NSButton *button = [window standardWindowButton:kind];
    if (!button) continue;
    NSRect rect = [button convertRect:button.bounds toView:window.contentView];
    NSRect target = [window.contentView convertRect:NSOffsetRect(rect, dx, dy) toView:button.superview];
    [button setFrameOrigin:target.origin];
  }
}

static void applyWindow(NSWindow *window, NSDictionary *settings, NSSize size) {
  window.styleMask |= NSWindowStyleMaskFullSizeContentView;
  window.titlebarAppearsTransparent = YES;
  window.titleVisibility = NSWindowTitleHidden;
  if (@available(macOS 11.0, *)) window.titlebarSeparatorStyle = NSTitlebarSeparatorStyleNone;
  window.opaque = NO;
  window.backgroundColor = NSColor.clearColor;
  window.contentView.layer.backgroundColor = NSColor.clearColor.CGColor;
  NSRect frame = window.frame;
  frame.size = size;
  [window setFrame:frame display:NO];
  window.minSize = NSMakeSize([settings[@"minimum"][0] doubleValue],
                              [settings[@"minimum"][1] doubleValue]);
  [window standardWindowButton:NSWindowZoomButton].enabled = [settings[@"zoom"] boolValue];
  [window center];
  NSVisualEffectView *backdrop = [[NSVisualEffectView alloc] initWithFrame:window.contentView.bounds];
  backdrop.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
  backdrop.material = [settings[@"material"] isEqual:@"menu"] ?
      NSVisualEffectMaterialMenu : NSVisualEffectMaterialSidebar;
  backdrop.blendingMode = NSVisualEffectBlendingModeBehindWindow;
  if ([settings[@"effect"] isEqual:@"active"]) backdrop.state = NSVisualEffectStateActive;
  if ([settings[@"effect"] isEqual:@"inactive"]) backdrop.state = NSVisualEffectStateInactive;
  [window.contentView addSubview:backdrop positioned:NSWindowBelow relativeTo:nil];
}

@interface T2PreviewDelegate : NSObject <NSApplicationDelegate, NSWindowDelegate>
@property(weak) NSWindow *window;
@property NSArray *position;
@end
@implementation T2PreviewDelegate
- (void)windowDidResize:(NSNotification *)notification { positionControls(self.window, self.position); }
- (void)windowDidChangeScreen:(NSNotification *)notification { positionControls(self.window, self.position); }
- (void)windowDidExitFullScreen:(NSNotification *)notification { positionControls(self.window, self.position); }
- (NSApplicationTerminateReply)applicationShouldTerminate:
    (NSApplication *)sender {
  [self.window close];
  return NSTerminateCancel;
}
@end
// Image bytes are immutable bundle resources. Match the renderer's ordered
// digest list to that same catalog before passing the live DOM to AppKit.
static NSData *documentFrame(NSData *wire, NSArray *catalog, NSDictionary **document) {
  NSMutableDictionary *frame = [NSJSONSerialization JSONObjectWithData:wire
                                       options:NSJSONReadingMutableContainers error:nil];
  if (![frame isKindOfClass:NSMutableDictionary.class]) return nil;
  id refs = frame[@"image_refs"];
  if (refs) {
    if (![refs isKindOfClass:NSArray.class] || [refs count] != catalog.count) return nil;
    for (NSUInteger i = 0; i < catalog.count; i++) {
      NSDictionary *asset = catalog[i];
      if (![refs[i] isEqual:@[asset[@"sha256"], asset[@"pixels_sha256"]]]) return nil;
    }
    frame[@"images"] = catalog;
    [frame removeObjectForKey:@"image_refs"];
    wire = [NSJSONSerialization dataWithJSONObject:frame options:0 error:nil];
  }
  *document = frame;
  return wire;
}
// A live producer owns its browser queues and may own a child session.
// Give it EOF first so it can retire those resources in order.
static void stopRenderer(NSTask *task, BOOL launched, NSPipe *commands, NSPipe *output, NSPipe *errors) {
  [commands.fileHandleForWriting closeFile];
  if (commands && launched) {
    NSTimeInterval until = NSProcessInfo.processInfo.systemUptime + 22;
    while (task.running && NSProcessInfo.processInfo.systemUptime < until)
      pcc_gui_metal_run_loop_pump();
  }
  if (task.running) {
    [task terminate];
    for (int i = 0; i < 50 && task.running; i++)
      [NSThread sleepForTimeInterval:.01];
    if (task.running)
      kill(task.processIdentifier, SIGKILL);
  }
  if (launched) [task waitUntilExit];
  output.fileHandleForReading.readabilityHandler = nil;
  errors.fileHandleForReading.readabilityHandler = nil;
  [output.fileHandleForReading closeFile];
  [errors.fileHandleForReading closeFile];
}

// Synchronous readback for a live, already-presented document. Bind the
// reply to the requested generation and node. Signed fixed point preserves
// subpixel dimensions without relying on the producer's floating-point ABI.
static BOOL replyBox(void *handle, NSFileHandle *channel, NSData *line, uint32_t generation) {
  NSString *query = [[NSString alloc] initWithData:line encoding:NSUTF8StringEncoding];
  NSScanner *scan = [NSScanner scannerWithString:query];
  NSInteger frame, node;
  PCCDocumentBox box;
  if (![scan scanString:@"T2_BROWSER_BOX " intoString:nil] ||
      ![scan scanInteger:&frame] || ![scan scanInteger:&node] || !scan.isAtEnd ||
      frame != generation || node < 0 || pcc_gui_document_measure(handle, node, &box))
    return NO;
  double values[] = {box.x, box.y, box.width, box.height,
                     box.left, box.top, box.right, box.bottom,
                     box.content_width, box.content_height,
                     box.client_width, box.client_height, box.column_gap, box.scale};
  uint32_t record[16] = {CFSwapInt32HostToLittle(generation), CFSwapInt32HostToLittle((uint32_t)node)};
  for (NSUInteger i = 0; i < 14; ++i) {
    double n = values[i] * 64;
    if (!isfinite(n) || n < INT32_MIN || n > INT32_MAX) return NO;
    record[i+2] = CFSwapInt32HostToLittle((uint32_t)(int32_t)llround(n));
  }
  return [channel writeData:[NSData dataWithBytes:record length:sizeof(record)] error:nil];
}
static BOOL replyScroll(void *handle, NSFileHandle *channel, NSData *line, uint32_t generation) {
  NSString *query = [[NSString alloc] initWithData:line encoding:NSUTF8StringEncoding];
  NSScanner *scan = [NSScanner scannerWithString:query];
  NSInteger frame, node, axes;
  double x, y, values[4];
  if (![scan scanString:@"T2_BROWSER_SCROLL " intoString:nil] ||
      ![scan scanInteger:&frame] || ![scan scanInteger:&node] || ![scan scanInteger:&axes] ||
      ![scan scanDouble:&x] || ![scan scanDouble:&y] || !scan.isAtEnd ||
      frame != generation || node < 0 || axes < 0 || axes > 3 ||
      pcc_gui_document_scroll(handle, node, (uint32_t)axes, x, y, values)) return NO;
  uint32_t record[6] = {CFSwapInt32HostToLittle(generation), CFSwapInt32HostToLittle((uint32_t)node)};
  for (NSUInteger i = 0; i < 4; ++i) {
    double n = values[i] * 64;
    if (!isfinite(n) || n < 0 || n > INT32_MAX) return NO;
    record[i+2] = CFSwapInt32HostToLittle((uint32_t)llround(n));
  }
  return [channel writeData:[NSData dataWithBytes:record length:sizeof(record)] error:nil];
}
static BOOL replyTextBox(void *handle, NSFileHandle *channel, NSData *line, uint32_t generation) {
  NSString *query = [[NSString alloc] initWithData:line encoding:NSUTF8StringEncoding];
  NSScanner *scan = [NSScanner scannerWithString:query];
  NSInteger frame, node, start, end;
  double rect[4];
  if (![scan scanString:@"T2_BROWSER_RANGE " intoString:nil] ||
      ![scan scanInteger:&frame] || ![scan scanInteger:&node] ||
      ![scan scanInteger:&start] || ![scan scanInteger:&end] || !scan.isAtEnd ||
      frame != generation || node < 0 || start < 0 || end < start || end > UINT32_MAX ||
      pcc_gui_document_text_rect(handle, node, (uint32_t)start, (uint32_t)end, rect)) return NO;
  uint32_t record[8] = {CFSwapInt32HostToLittle(generation), CFSwapInt32HostToLittle((uint32_t)node),
                        CFSwapInt32HostToLittle((uint32_t)start), CFSwapInt32HostToLittle((uint32_t)end)};
  for (NSUInteger i = 0; i < 4; ++i) {
    double n = rect[i] * 64;
    if (!isfinite(n) || n < INT32_MIN || n > INT32_MAX) return NO;
    record[i+4] = CFSwapInt32HostToLittle((uint32_t)(int32_t)llround(n));
  }
  return [channel writeData:[NSData dataWithBytes:record length:sizeof(record)] error:nil];
}
// A route requires both a request and the producer's clean handoff exit.
// Neither the command stream nor the renderer can name an executable.
static const int nextDocument = 42;
static void retireWindow(void **previous) {
  if (*previous) pcc_gui_metal_window_close(*previous);
  *previous = NULL;
}

static int runDocument(int argc, const char **argv, NSString *resources, NSDictionary *info,
                       BOOL entry, void **previous) {
  @autoreleasepool {
    NSTimeInterval enteredAt = NSProcessInfo.processInfo.systemUptime;
    BOOL paired = entry || info[@"PCCDocumentEntry"] != nil;
    NSDictionary *settings = info[@"PCCDocumentWindow"];
    NSString *renderer =
        [resources stringByAppendingPathComponent:@"translated-renderer"];
    NSString *capture = nil, *receipt = nil, *snapshot = nil;
    NSMutableArray<NSString *> *exercise = [NSMutableArray array];
    NSArray *buttons = info[@"TAGDocumentButtons"];
    NSString *passwordID = info[@"TAGDocumentPasswordInput"];
    BOOL clicks = [buttons isKindOfClass:NSArray.class] && buttons.count > 0;
    BOOL layout = [info[@"PCCDocumentLayout"] boolValue];
    BOOL events = [info[@"PCCDocumentEvents"] boolValue];
    NSString *actions = nil;
    BOOL once = NO, backgroundExercise = NO, observeLayout = NO;
    CGFloat exerciseScale = 0;
    int64_t requestedWidth = [info[@"PCCDocumentWidth"] longLongValue] ?: 600;
    int64_t requestedHeight = [info[@"PCCDocumentHeight"] longLongValue] ?: 700;
    for (int i = 1; i < argc; i++) {
      if (paired && (!strcmp(argv[i], "--renderer") || !strcmp(argv[i], "--snapshot"))) return 2;
      if (strcmp(argv[i], "--renderer") == 0 && i + 1 < argc)
        renderer = [NSString stringWithUTF8String:argv[++i]];
      else if (strcmp(argv[i], "--capture") == 0 && i + 1 < argc)
        capture = [NSString stringWithUTF8String:argv[++i]];
      else if (strcmp(argv[i], "--receipt") == 0 && i + 1 < argc)
        receipt = [NSString stringWithUTF8String:argv[++i]];
      else if (strcmp(argv[i], "--snapshot") == 0 && i + 1 < argc)
        snapshot = [NSString stringWithUTF8String:argv[++i]];
      else if (strcmp(argv[i], "--width") == 0 && i + 1 < argc) {
        ++i;
        if (!entry) requestedWidth = atoll(argv[i]);
      } else if (strcmp(argv[i], "--height") == 0 && i + 1 < argc) {
        ++i;
        if (!entry) requestedHeight = atoll(argv[i]);
      }
      else if (strcmp(argv[i], "--activate") == 0 && i + 1 < argc)
        [exercise addObject:[NSString stringWithUTF8String:argv[++i]]];
      else if (strcmp(argv[i], "--exercise-password") == 0)
        [exercise addObject:@"@test-password"];
      else if (strcmp(argv[i], "--exercise-password-assignment") == 0)
        [exercise addObject:@"@test-password-assignment"];
      else if (!entry && strcmp(argv[i], "--layout") == 0)
        layout = YES;
      else if (!entry && strcmp(argv[i], "--events") == 0)
        events = YES;
      else if (strcmp(argv[i], "--exercise-events") == 0 && i + 1 < argc)
        actions = [NSString stringWithUTF8String:argv[++i]];
      else if (strcmp(argv[i], "--display-scale") == 0) {
        if (++i >= argc || (strcmp(argv[i], "1") && strcmp(argv[i], "2"))) return 2;
        exerciseScale = atof(argv[i]);
      }
      else if (strcmp(argv[i], "--observe-layout") == 0)
        observeLayout = YES;
      else if (strcmp(argv[i], "--background-exercise") == 0)
        backgroundExercise = YES;
      else if (strcmp(argv[i], "--once") == 0)
        once = YES;
    }
    if (entry) {
      actions = nil;
      receipt = [receipt stringByAppendingString:@".entry"];
      capture = [[capture stringByDeletingPathExtension] stringByAppendingString:@".entry.png"];
    } else if (paired) {
      [exercise removeAllObjects];
    }
    if (requestedWidth < 1 || requestedHeight < 1 ||
        requestedWidth > 8192 || requestedHeight > 8192) return 2;
    if (observeLayout && (!once || !receipt)) return 2;
    if (exerciseScale && !backgroundExercise) return 2;
    if (layout && (clicks || snapshot)) return 2;
    if ((events && !layout) || (actions && (!events || !once))) return 2;
    if (backgroundExercise && (!once || (!actions && !clicks))) return 2;
    PCCDocumentEventPump *pump = events ? [PCCDocumentEventPump new] : nil;
    pump.once = once;
    pump.receipt = receipt;
    if (actions) {
      NSData *source = [NSData dataWithContentsOfFile:actions];
      if (!source || source.length > 1024 * 1024) return 2;
      NSArray *program = [NSJSONSerialization JSONObjectWithData:source options:0 error:nil];
      if (![program isKindOfClass:NSArray.class] || program.count > 256) return 2;
      pump.exercise = program;
    }
    if ((clicks && snapshot) || (exercise.count && (!clicks || !once))) {
      fprintf(stderr, "Click exercise requires a live interactive one-shot window.\n");
      return 2;
    }
    if (!layout && !clicks && !snapshot) {
      NSString *candidate =
          [resources stringByAppendingPathComponent:@"initial-frame.json"];
      if ([[NSFileManager defaultManager] fileExistsAtPath:candidate])
        snapshot = candidate;
    }
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:renderer];
    NSMutableDictionary *environment =
        [NSProcessInfo.processInfo.environment mutableCopy];
    // An offset cannot identify a zone or its daylight-saving rules.
    // Preserve an explicit process zone in tests and user launches.
    if (layout && !environment[@"TZ"])
      environment[@"TZ"] = NSTimeZone.systemTimeZone.name;
    environment[@"TAGC_PRESENTATION"] = @"1";
    if (clicks) {
      environment[@"TAGC_DOCUMENT_CLICKS"] = @"1";
    } else {
      [environment removeObjectForKey:@"TAGC_DOCUMENT_CLICKS"];
    }
    NSData *catalogBytes = [NSData dataWithContentsOfFile:[resources stringByAppendingPathComponent:@"image-catalog.json"]];
    NSArray *catalog = catalogBytes ? [NSJSONSerialization JSONObjectWithData:catalogBytes options:0 error:nil] : nil;
    [environment removeObjectForKey:@"TAGC_FRAME_IMAGE_REFS"];
    if ([catalog isKindOfClass:NSArray.class]) environment[@"TAGC_FRAME_IMAGE_REFS"] = @"1";
    if (layout) environment[@"PCC_DOCUMENT_LAYOUT"] = @"1";
    else [environment removeObjectForKey:@"PCC_DOCUMENT_LAYOUT"];
    if (events) environment[@"PCC_DOCUMENT_EVENTS"] = @"1";
    else [environment removeObjectForKey:@"PCC_DOCUMENT_EVENTS"];
    task.environment = environment;
    if (!snapshot) task.qualityOfService = NSQualityOfServiceUserInitiated;
    NSPipe *commands = [NSPipe pipe];
    if (clicks || layout) task.standardInput = commands;
    task.arguments = @[];
    NSPipe *output = [NSPipe pipe], *errors = [NSPipe pipe];
    task.standardOutput = output;
    task.standardError = errors;
    NSLock *lock = [NSLock new];
    NSMutableData *buffer = [NSMutableData data],
                  *diagnostic = [NSMutableData data];
    __block BOOL overflow = NO, outputClosed = NO;
    __block NSUInteger consumed = 0;
    if (snapshot) {
      NSData *cached = [NSData dataWithContentsOfFile:snapshot];
      if (cached) {
        [buffer appendData:[@"T2_BROWSER_FRAME "
                               dataUsingEncoding:NSUTF8StringEncoding]];
        [buffer appendData:cached];
        [buffer appendData:[@"\n" dataUsingEncoding:NSUTF8StringEncoding]];
      }
    }
    output.fileHandleForReading.readabilityHandler = ^(NSFileHandle *file) {
      NSData *data = file.availableData;
      [lock lock];
      if (!data.length) outputClosed = YES;
      const NSUInteger limit = 16 * 1024 * 1024;
      if (buffer.length - consumed + data.length <= limit) {
        if (consumed && (consumed >= 1024 * 1024 || buffer.length + data.length > limit)) {
          [buffer replaceBytesInRange:NSMakeRange(0, consumed) withBytes:NULL length:0];
          consumed = 0;
        }
        [buffer appendData:data];
      } else {
        overflow = YES;
      }
      [lock unlock];
      if (!data.length)
        file.readabilityHandler = nil;
    };
    errors.fileHandleForReading.readabilityHandler = ^(NSFileHandle *file) {
      NSData *data = file.availableData;
      [lock lock];
      if (diagnostic.length + data.length <= 1024 * 1024)
        [diagnostic appendData:data];
      [lock unlock];
      if (!data.length)
        file.readabilityHandler = nil;
    };
    NSError *error = nil;
    BOOL launched = [task launchAndReturnError:&error];
    NSTimeInterval launchedAt = NSProcessInfo.processInfo.systemUptime;
    pump.launchedAt = launchedAt;

    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
    static dispatch_once_t launchOnce;
    dispatch_once(&launchOnce, ^{ [NSApp finishLaunching]; });
    for (NSString *name in
         [[NSFileManager defaultManager] contentsOfDirectoryAtPath:resources
                                                             error:nil])
      if ([@[ @"ttf", @"otf", @"woff2" ] containsObject:name.pathExtension])
        CTFontManagerRegisterFontsForURL(
            (__bridge CFURLRef)[NSURL
                fileURLWithPath:[resources
                                    stringByAppendingPathComponent:name]],
            kCTFontManagerScopeProcess, NULL);
    NSString *loadingTitle =
        NSBundle.mainBundle.infoDictionary[@"CFBundleDisplayName"]
            ?: @"Translated preview";
    void *handle = pcc_gui_metal_window_create(loadingTitle.UTF8String,
                                               requestedWidth, requestedHeight);
    if (!handle) {
      stopRenderer(task, launched, (clicks || layout) ? commands : nil, output, errors);
      return 2;
    }
    NSWindow *window = (__bridge NSWindow *)handle;
    BOOL resize = settings ? [settings[@"resize"] boolValue] : !entry;
    BOOL fullscreen = settings ? [settings[@"fullscreen"] boolValue] : !entry;
    if (resize) window.styleMask |= NSWindowStyleMaskResizable;
    else window.styleMask &= ~NSWindowStyleMaskResizable;
    window.appearance = [NSAppearance appearanceNamed:NSAppearanceNameAqua];
    window.collectionBehavior |= fullscreen ? NSWindowCollectionBehaviorFullScreenPrimary :
                                               NSWindowCollectionBehaviorFullScreenNone;
    if (settings) applyWindow(window, settings, NSMakeSize(requestedWidth, requestedHeight));
    // Test captures must use a physical display at the requested backing
    // scale. A scaled-up bitmap would conceal rounding and font differences.
    if (exerciseScale) {
      for (NSScreen *screen in NSScreen.screens) {
        NSRect area = screen.visibleFrame;
        if (screen.backingScaleFactor != exerciseScale ||
            NSWidth(area) < NSWidth(window.frame) || NSHeight(area) < NSHeight(window.frame)) continue;
        [window setFrameOrigin:NSMakePoint(floor(NSMidX(area) - NSWidth(window.frame) / 2),
                                           floor(NSMidY(area) - NSHeight(window.frame) / 2))];
        break;
      }
      if (window.screen.backingScaleFactor != exerciseScale) {
        fprintf(stderr, "No matching document test display.\n");
        stopRenderer(task, launched, (clicks || layout) ? commands : nil, output, errors);
        pcc_gui_metal_window_close(handle);
        return 2;
      }
    }
    const NSSize exerciseSize = window.contentView.bounds.size;
    __attribute__((objc_precise_lifetime)) T2PreviewDelegate *delegate = [T2PreviewDelegate new];
    delegate.window = window;
    delegate.position = settings[@"controls_origin"];
    if (settings) window.delegate = delegate;
    NSApp.delegate = delegate;
    NSMenu *menu = [NSMenu new], *appMenu = [NSMenu new];
    NSMenuItem *app = [NSMenuItem new];
    app.submenu = appMenu;
    [appMenu addItemWithTitle:[@"Quit " stringByAppendingString:loadingTitle]
                       action:@selector(terminate:)
                keyEquivalent:@"q"];
    [menu addItem:app];
    NSMenuItem *editItem = [NSMenuItem new];
    NSMenu *editMenu = [[NSMenu alloc] initWithTitle:@"Edit"];
    [editMenu addItemWithTitle:@"Paste" action:@selector(paste:) keyEquivalent:@"v"];
    [editMenu addItemWithTitle:@"Select All" action:@selector(selectAll:) keyEquivalent:@"a"];
    editItem.submenu = editMenu;
    [menu addItem:editItem];
    NSApp.mainMenu = menu;
    NSView *placeholder =
        [[NSView alloc] initWithFrame:window.contentView.bounds];
    placeholder.wantsLayer = YES;
    placeholder.layer.backgroundColor = NSColor.windowBackgroundColor.CGColor;
    placeholder.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    [window.contentView addSubview:placeholder];
    NSTextField *loading = [NSTextField labelWithString:@"Opening application…"];
    loading.frame = NSMakeRect(0, NSMidY(placeholder.bounds) - 28, NSWidth(placeholder.bounds), 26);
    loading.autoresizingMask = NSViewWidthSizable | NSViewMinYMargin | NSViewMaxYMargin;
    loading.alignment = NSTextAlignmentCenter;
    loading.font = [NSFont systemFontOfSize:17 weight:NSFontWeightMedium];
    [placeholder addSubview:loading];
    NSProgressIndicator *spinner = [[NSProgressIndicator alloc] initWithFrame:
        NSMakeRect(NSMidX(placeholder.bounds) - 9, NSMidY(placeholder.bounds) + 6, 18, 18)];
    spinner.style = NSProgressIndicatorStyleSpinning;
    spinner.controlSize = NSControlSizeSmall;
    spinner.autoresizingMask = NSViewMinXMargin | NSViewMaxXMargin | NSViewMinYMargin | NSViewMaxYMargin;
    [placeholder addSubview:spinner];
    [spinner startAnimation:nil];
    // An automated exercise can draw an ordinary NSWindow behind the
    // user's work. Never manufacture a key-window or focus notification.
    BOOL deferred = (entry || [settings[@"show_on_frame"] boolValue]) && launched;
    if (backgroundExercise) {
      // Do not mix external clicks and window drags with the exercise's
      // own AppKit events. Keep the ordinary foreground window interactive.
      [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
      window.ignoresMouseEvents = YES;
      if (!deferred) [window orderBack:nil];
    } else if (!deferred) {
      pcc_gui_metal_window_show(handle);
    }
    if (!deferred) retireWindow(previous);
    NSTimeInterval windowShownAt = receipt && !deferred ? NSProcessInfo.processInfo.systemUptime : 0;
    if (!launched) {
      [spinner stopAnimation:nil];
      loading.stringValue = @"The translated renderer could not start.";
      fprintf(stderr, "%s\n", error.description.UTF8String);
    }
    BOOL presented = NO, captured = NO, awaitingFrame = NO;
    BOOL rendererFailed = NO;
    NSString *documentStatus = info[@"PCCDocumentStatus"];
    if (!entry && !documentStatus && clicks) documentStatus = PCC_DOCUMENT_DEFAULT_STATUS;
    BOOL requestedNext = NO;
    NSData *route = [@"PCC_DOCUMENT_NEXT" dataUsingEncoding:NSUTF8StringEncoding];
    uint32_t generation = 0;
    NSUInteger exercised = 0;
    NSDate *start = [NSDate date];
    NSTimeInterval requestedAt = launchedAt, receivedAt = 0, presentBegin = 0, presentEnd = 0;
    NSData *frame = nil;
    NSDictionary *currentDocument = nil;
    NSString *pendingButtonID = nil;
    BOOL waitingForNavigation = NO;
    NSProgressIndicator *navigationSpinner = [NSProgressIndicator new];
    navigationSpinner.style = NSProgressIndicatorStyleSpinning;
    navigationSpinner.controlSize = NSControlSizeSmall;
    navigationSpinner.autoresizingMask = NSViewMinXMargin | NSViewMinYMargin;
    BOOL bufferedLines = NO;
    NSTimeInterval nextPump = 0;
    // A one-shot background interaction must service synchronous layout
    // replies even when its window is occluded. Allow normal system sleep
    // and release the activity as soon as the exercise ends.
    id<NSObject> exerciseActivity = nil;
    if (backgroundExercise)
      exerciseActivity = [NSProcessInfo.processInfo
          beginActivityWithOptions:NSActivityUserInitiatedAllowingIdleSystemSleep
                            reason:@"Complete the requested document interaction"];
    while (!pcc_gui_metal_window_is_closed(handle)) { @autoreleasepool {
      // The window pump can sleep for 20 ms. Service it regularly during a
      // burst, without imposing that idle delay on every line in the pipe.
      if (!bufferedLines || NSProcessInfo.processInfo.systemUptime >= nextPump) {
        pcc_gui_metal_run_loop_pump();
        nextPump = NSProcessInfo.processInfo.systemUptime + .008;
      }
      if (*previous && pcc_gui_metal_window_is_closed(*previous)) break;
      [lock lock];
      BOOL tooBig = overflow;
      NSData *line = nil;
      if (buffer.length > consumed && !tooBig) {
        const uint8_t *start = (const uint8_t *)buffer.bytes + consumed;
        const uint8_t *end = memchr(start, '\n', buffer.length - consumed);
        if (end) {
          NSUInteger count = end - start;
          line = [buffer subdataWithRange:NSMakeRange(consumed, count)];
          consumed += count + 1;
          if (consumed == buffer.length) {
            buffer.length = 0;
            consumed = 0;
          }
        }
      }
      bufferedLines = line != nil && consumed < buffer.length;
      // Task termination may precede the last pipe callback. Consume every
      // complete output line before deciding that a frame is missing.
      BOOL drained = (!launched || outputClosed) && !line;
      [lock unlock];
      if (tooBig) { pcc_gui_document_status(handle, "Renderer output exceeded limit."); break; }
      if (line) {
        if (entry && [line isEqualToData:route]) {
          requestedNext = YES;
          break;
        }
        NSData *prefix = [@"T2_BROWSER_FRAME " dataUsingEncoding:NSUTF8StringEncoding];
        if (line.length >= prefix.length && memcmp(line.bytes, prefix.bytes, prefix.length) == 0) {
            if (pump.ready || pump.closed) { rendererFailed = YES; break; }
            if (receipt) receivedAt = NSProcessInfo.processInfo.systemUptime;
            frame = [line subdataWithRange:NSMakeRange(prefix.length, line.length - prefix.length)];
            NSDictionary *data = nil;
            frame = documentFrame(frame, catalog, &data);
            NSInteger passwordNode = -1;
            if (clicks && passwordID) {
              for (NSDictionary *node in data[@"nodes"])
                if ([node[@"attributes"][@"id"] isEqual:passwordID]) passwordNode = [node[@"index"] integerValue];
            }
            if (receipt) presentBegin = NSProcessInfo.processInfo.systemUptime;
            int rc = frame ? pcc_gui_document_present_with_password(handle, frame.bytes, frame.length, passwordNode) : 3;
            if (receipt) presentEnd = NSProcessInfo.processInfo.systemUptime;
            if (rc == 0) {
              presented = YES;
              captured = NO;
              awaitingFrame = NO;
              generation++;
              waitingForNavigation = NO;
              [navigationSpinner stopAnimation:nil];
              [navigationSpinner removeFromSuperview];
              currentDocument = data;
              [spinner stopAnimation:nil];
              [placeholder removeFromSuperview];
              if (clicks) {
                for (NSDictionary *node in data[@"nodes"]) {
                  if ([buttons containsObject:node[@"attributes"][@"id"] ?: @""])
                    pcc_gui_document_enable_button(handle, [node[@"index"] longLongValue]);
                }
              }
              if (settings) pcc_gui_document_first_mouse(handle, [settings[@"first_mouse"] boolValue]);
              if (documentStatus)
                pcc_gui_document_status(handle, documentStatus.UTF8String);
              else if (entry || (events && !pump.acknowledged))
                pcc_gui_document_status(handle, "");
              NSString *title = data[@"title"];
              if (title.length)
                window.title = (events || entry) ? title : [title stringByAppendingString:@" — translated preview"];
              if (deferred) {
                deferred = NO;
                if (backgroundExercise) [window orderBack:nil];
                else pcc_gui_metal_window_show(handle);
                if (receipt) windowShownAt = NSProcessInfo.processInfo.systemUptime;
                retireWindow(previous);
              }
              positionControls(window, delegate.position);
              [window displayIfNeeded];
            } else {
              [spinner stopAnimation:nil];
              loading.stringValue = @"The translated document could not be presented.";
              if (presented) pcc_gui_document_status(handle, "The view could not be updated.");
              if (once) { presented = NO; break; }
            }
        } else if (layout && line.length >= 18 && memcmp(line.bytes, "T2_BROWSER_SCROLL ", 18) == 0) {
          if (!presented || pump.ready || pump.closed ||
              !replyScroll(handle, commands.fileHandleForWriting, line, generation)) {
            fprintf(stderr, "Invalid or stale scroll measurement.\n");
            rendererFailed = YES;
            break;
          }
        } else if (layout && line.length >= 17 && memcmp(line.bytes, "T2_BROWSER_RANGE ", 17) == 0) {
          if (!presented || pump.ready || pump.closed ||
              !replyTextBox(handle, commands.fileHandleForWriting, line, generation)) {
            fprintf(stderr, "Invalid or stale text measurement.\n");
            rendererFailed = YES;
            break;
          }
        } else if (events && line.length >= 17 && memcmp(line.bytes, "T2_BROWSER_READY ", 17) == 0) {
          if (!presented || ![pump accept:line handle:handle generation:generation]) {
            fprintf(stderr, "Invalid or stale document event request.\n");
            rendererFailed = YES;
            break;
          }
        } else if (layout && line.length >= 15 && memcmp(line.bytes, "T2_BROWSER_BOX ", 15) == 0) {
          if (!presented || pump.ready || pump.closed ||
              !replyBox(handle, commands.fileHandleForWriting, line, generation)) {
            fprintf(stderr, "Invalid or stale document measurement.\n");
            presented = NO;
            break;
          }
        } else if (!presented) {
          NSString *phase = [[NSString alloc] initWithData:line encoding:NSUTF8StringEncoding];
          if ([phase hasPrefix:@"t2p-browser-replay: original main IPC handlers installed"])
            loading.stringValue = @"Starting window…";
          if ([phase isEqual:@"t2p-browser-replay: original preload initialization completed"])
            loading.stringValue = info[@"PCCDocumentOpeningLabel"] ?: PCC_DOCUMENT_DEFAULT_OPENING;
        }
      }
      if (presented && !captured) {
        [window displayIfNeeded];
        pcc_gui_metal_run_loop_pump();
        NSTimeInterval displayedAt = receipt ? NSProcessInfo.processInfo.systemUptime : 0;
        NSString *frameReceipt = generation <= 1 ? receipt : [receipt stringByAppendingFormat:@".%u", generation];
        NSString *frameCapture = generation <= 1 ? capture : [[capture stringByDeletingPathExtension] stringByAppendingFormat:@".%u.png", generation];
        if (capture)
          pcc_gui_metal_window_capture(handle,
                                       frameCapture.fileSystemRepresentation);
        if (receipt) {
          positionControls(window, delegate.position);
          if (observeLayout) {
            NSDictionary *metrics = pcc_gui_document_layout_observation(handle);
            NSData *report = metrics ? [NSJSONSerialization dataWithJSONObject:metrics options:0 error:nil] : nil;
            if (![report writeToFile:[frameReceipt stringByAppendingString:@".layout.json"] atomically:YES]) {
              rendererFailed = YES;
              break;
            }
          }
          [frame writeToFile:[frameReceipt stringByAppendingString:@".frame.json"]
                  atomically:YES];
          NSDictionary *data = [NSJSONSerialization JSONObjectWithData:frame
                                                               options:0
                                                                 error:nil];
          NSMutableArray *rects = [NSMutableArray array];
          for (NSDictionary *node in data[@"nodes"]) {
            NSString *identifier = node[@"attributes"][@"id"];
            if (identifier.length) {
              double r[4];
              if (pcc_gui_document_rect(handle, [node[@"index"] longLongValue],
                                        r) == 0)
                [rects addObject:@{
                  @"id" : identifier,
                  @"x" : @(r[0]),
                  @"y" : @(r[1]),
                  @"width" : @(r[2]),
                  @"height" : @(r[3])
                }];
            }
          }
          NSDictionary *result = @{
            @"translated_document_presented" : @YES,
            @"node_count" : @(pcc_gui_document_node_count(handle)),
            @"width" : @(window.contentView.bounds.size.width),
            @"height" : @(window.contentView.bounds.size.height),
            @"resizable" : @((window.styleMask & NSWindowStyleMaskResizable) != 0),
            @"full_content" : @((window.styleMask & NSWindowStyleMaskFullSizeContentView) != 0),
            @"controls_origin" : buttonOrigin(window),
            @"minimum" : @[@(window.minSize.width), @(window.minSize.height)],
            @"interactive_application" : @(pump.acknowledged),
            @"frame_number" : @(generation),
              @"document_status" : documentStatus ?: @"",
            @"elapsed_seconds" : @(NSProcessInfo.processInfo.systemUptime - launchedAt),
            @"native_timing" : @{
              @"main_to_window_shown_seconds" : @(windowShownAt - enteredAt),
              @"main_to_renderer_launch_seconds" : @(launchedAt - enteredAt),
              @"request_to_frame_received_seconds" : @(receivedAt - requestedAt),
              @"decode_and_bind_seconds" : @(presentBegin - receivedAt),
              @"pcc_gui_document_present_seconds" : @(presentEnd - presentBegin),
              @"present_to_display_pump_seconds" : @(displayedAt - presentEnd),
              @"frame_received_to_display_pump_seconds" : @(displayedAt - receivedAt)
            },
            @"rects" : rects
          };
          [[NSJSONSerialization dataWithJSONObject:result
                                           options:NSJSONWritingPrettyPrinted
                                             error:nil] writeToFile:frameReceipt
                                                         atomically:YES];
        }
        captured = YES;
        if (once && !layout && exercised == exercise.count)
          break;
        if (once && clicks && exercised < exercise.count) {
          NSString *identifier = exercise[exercised++];
          NSDictionary *data = [NSJSONSerialization JSONObjectWithData:frame options:0 error:nil];
          BOOL sent = NO;
          BOOL assignment = [identifier isEqual:@"@test-password-assignment"];
          if (([identifier isEqual:@"@test-password"] || assignment) && passwordID) {
            NSView *document = window.contentView.subviews.lastObject;
            for (NSView *child in document.subviews) {
              if (![child isKindOfClass:NSSecureTextField.class]) continue;
              NSSecureTextField *field = (NSSecureTextField *)child;
              NSPoint center = NSMakePoint(NSMidX(field.bounds), NSMidY(field.bounds));
              NSPoint hitPoint = [field convertPoint:center toView:window.contentView];
              NSView *hit = [window.contentView hitTest:hitPoint];
              if (!hit || (hit != field && hit != field.currentEditor && ![hit isDescendantOf:field])) continue;
              if (!field.currentEditor || field.currentEditor != window.firstResponder) {
                NSPoint point = [field convertPoint:center toView:nil];
                for (NSNumber *kind in @[@(NSEventTypeLeftMouseUp), @(NSEventTypeLeftMouseDown)]) {
                  NSEvent *event = [NSEvent mouseEventWithType:kind.unsignedIntegerValue location:point
                      modifierFlags:0 timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:window.windowNumber
                      context:nil eventNumber:0 clickCount:1 pressure:1];
                  [NSApp postEvent:event atStart:YES];
                }
                pcc_gui_metal_run_loop_pump();
              }
              NSTextView *editor = (NSTextView *)field.currentEditor;
              if (!editor || window.firstResponder != editor) continue;
              // Only built-in non-secret values cross this diagnostic.
              // Replacements must also exercise a nonempty field selection.
              [editor selectAll:nil];
              [editor insertText:(assignment ? @"SAMPLE=invalid" : @"fixture-only")
                 replacementRange:editor.selectedRange];
              sent = YES;
              break;
            }
          }
          for (NSDictionary *node in data[@"nodes"]) {
            if (![node[@"attributes"][@"id"] isEqual:identifier] || ![buttons containsObject:identifier]) continue;
            double box[4];
            if (pcc_gui_document_rect(handle, [node[@"index"] longLongValue], box) || box[2] <= 0 || box[3] <= 0) continue;
            NSView *view = window.contentView.subviews.lastObject;
            NSPoint point = [view convertPoint:NSMakePoint(box[0]+box[2]/2, box[1]+box[3]/2) toView:nil];
            NSPoint contentPoint = [window.contentView convertPoint:point fromView:nil];
            NSView *hit = [window.contentView hitTest:contentPoint];
            if (hit != view) continue;
            for (NSNumber *kind in @[@(NSEventTypeLeftMouseDown), @(NSEventTypeLeftMouseUp)]) {
              NSEvent *event = [NSEvent mouseEventWithType:kind.unsignedIntegerValue location:point modifierFlags:0 timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:window.windowNumber context:nil eventNumber:0 clickCount:1 pressure:1];
              if (event.type == NSEventTypeLeftMouseDown) [hit mouseDown:event];
              else [hit mouseUp:event];
            }
            sent = YES;
            break;
          }
          if (!sent) { presented = NO; break; }
        }
      }
      if (exerciseScale && (window.backingScaleFactor != exerciseScale ||
                            !NSEqualSizes(window.contentView.bounds.size, exerciseSize))) {
        fprintf(stderr, "The document exercise viewport or display scale changed.\n");
        rendererFailed = YES;
        break;
      }
      if (pump.ready && ![pump advance:window document:currentDocument channel:commands.fileHandleForWriting]) {
        fprintf(stderr, "Document event was not accepted at step %lu.\n", (unsigned long)pump.step);
        rendererFailed = YES;
        break;
      }
      if (clicks && presented && task.running) {
        int64_t index = pcc_gui_document_take_click(handle);
        if (index >= 0 && (NSUInteger)index < [currentDocument[@"nodes"] count]) {
          NSString *identifier = currentDocument[@"nodes"][index][@"attributes"][@"id"];
          if (!pendingButtonID && [buttons containsObject:identifier]) pendingButtonID = identifier;
        }
        // Advertised logical focus belongs to this document generation.
        // Keep edits and any queued click until the new activation is drawn.
        NSDictionary *focus = currentDocument[@"focus"];
        if (!once && !awaitingFrame && focus && [focus[@"active"] boolValue] != window.isKeyWindow) {
          uint32_t words[2] = {CFSwapInt32HostToLittle(generation),
                               CFSwapInt32HostToLittle(window.isKeyWindow ? 0x7fffffffu : 0x7ffffffeu)};
          NSData *record = [NSData dataWithBytes:words length:sizeof(words)];
          if (![commands.fileHandleForWriting writeData:record error:nil]) { presented = NO; break; }
          awaitingFrame = YES;
          if (receipt) requestedAt = NSProcessInfo.processInfo.systemUptime;
        }
        if (!awaitingFrame) {
          uint8_t input[8192];
          uint32_t length = 0, selectionStart = 0, selectionEnd = 0;
          int64_t edited = pcc_gui_document_take_password_selection(handle, input, sizeof(input),
              &length, &selectionStart, &selectionEnd);
          NSInteger target = edited;
          if (edited < 0 && pendingButtonID) {
            for (NSDictionary *node in currentDocument[@"nodes"]) {
              if (![node[@"attributes"][@"id"] isEqual:pendingButtonID] || node[@"attributes"][@"disabled"]) continue;
              double box[4];
              NSInteger number = [node[@"index"] integerValue];
              if (!pcc_gui_document_rect(handle, number, box) && box[2] > 0 && box[3] > 0) target = number;
            }
            pendingButtonID = nil;
          }
          if (target >= 0) {
            uint32_t tag = (uint32_t)target | (edited >= 0 ? 0x80000000u : 0u);
            BOOL selected = edited >= 0 && [currentDocument[@"inputSelection"] isEqual:@YES];
            if (selected) tag |= 0x40000000u;
            uint32_t words[3] = {CFSwapInt32HostToLittle(generation), CFSwapInt32HostToLittle(tag),
                                 CFSwapInt32HostToLittle(length)};
            NSMutableData *record = [NSMutableData dataWithBytes:words length:edited >= 0 ? 12 : 8];
            if (edited >= 0) [record appendBytes:input length:length];
            if (selected) {
              uint32_t range[2] = {CFSwapInt32HostToLittle(selectionStart), CFSwapInt32HostToLittle(selectionEnd)};
              [record appendBytes:range length:sizeof(range)];
            }
            BOOL sent = [commands.fileHandleForWriting writeData:record error:nil];
            if (edited >= 0) {
              for (uint32_t i = 0; i < length; ++i) ((volatile uint8_t *)input)[i] = 0;
              [record resetBytesInRange:NSMakeRange(12, record.length - 12)];
            }
            if (!sent) { presented = NO; break; }
            if (receipt) requestedAt = NSProcessInfo.processInfo.systemUptime;
            awaitingFrame = YES;
            waitingForNavigation = edited < 0;
            start = [NSDate date];
          }
        }
      }
      if (awaitingFrame && drained) {
        [navigationSpinner stopAnimation:nil];
        [navigationSpinner removeFromSuperview];
        waitingForNavigation = NO;
        awaitingFrame = NO;
        pcc_gui_document_status(handle, "Renderer stopped before the view was updated.");
        if (once) { presented = NO; break; }
      }
      if (!entry && waitingForNavigation && -start.timeIntervalSinceNow > .5 && !navigationSpinner.superview) {
        NSView *document = window.contentView.subviews.lastObject;
        navigationSpinner.frame = NSMakeRect(NSWidth(document.bounds)-25, NSHeight(document.bounds)-23, 16, 16);
        [document addSubview:navigationSpinner];
        [navigationSpinner startAnimation:nil];
      }
      if (clicks && once && presented && (drained || -start.timeIntervalSinceNow > 200) && exercised > generation-1) {
        presented = NO; break;
      }
      if (layout && presented && drained && launched && !task.running) {
        if (!rendererFailed && (task.terminationStatus != 0 || (events && !pump.closed))) {
          rendererFailed = YES;
          pcc_gui_document_status(handle, "Renderer stopped. Showing the last frame.");
          fprintf(stderr, "Document renderer exited with status %d.\n", task.terminationStatus);
        }
        if (once) break;
      }
      if (!presented && drained && -start.timeIntervalSinceNow > 2) {
        [spinner stopAnimation:nil];
        loading.stringValue = @"Renderer stopped before a document was ready. "
                              @"See the diagnostic log.";
        if (deferred && !once) {
          pcc_gui_metal_window_show(handle);
          deferred = NO;
          retireWindow(previous);
        }
        if (once)
          break;
      }
      if (!layout && -start.timeIntervalSinceNow > 180 && !presented) {
        [spinner stopAnimation:nil];
        loading.stringValue = @"Renderer timed out.";
        if (deferred && !once) {
          pcc_gui_metal_window_show(handle);
          deferred = NO;
          retireWindow(previous);
        }
        if (once)
          break;
      }
      if (!line) [NSThread sleepForTimeInterval:.01];
    }}
    if (exerciseActivity) [NSProcessInfo.processInfo endActivity:exerciseActivity];
    stopRenderer(task, launched, (clicks || layout) ? commands : nil, output, errors);
    if (receipt) {
      [lock lock];
      [diagnostic writeToFile:[receipt stringByAppendingString:@".stderr"]
                   atomically:YES];
      [lock unlock];
    }
    NSApp.delegate = nil;
    if (settings) window.delegate = nil;
    if (requestedNext && launched && task.terminationReason == NSTaskTerminationReasonExit &&
        task.terminationStatus == nextDocument && (!once || exercised == exercise.count) &&
        !pcc_gui_metal_window_is_closed(handle)) {
      if (presented) {
        // Keep the current frame visible until the new document is ready.
        window.ignoresMouseEvents = YES;
        [window makeFirstResponder:nil];
        *previous = handle;
      } else {
        pcc_gui_metal_window_close(handle);
      }
      return nextDocument;
    }
    pcc_gui_metal_window_close(handle);
    if (requestedNext) return 1;
    return presented && !rendererFailed && (!events || !once || pump.closed) &&
           (!exercise.count || (generation == exercise.count + 1 && !awaitingFrame)) ? 0 : 1;
  }
}

int main(int argc, const char **argv) {
  @autoreleasepool {
    NSString *resources = NSBundle.mainBundle.resourcePath;
    NSDictionary *info = NSBundle.mainBundle.infoDictionary;
    NSDictionary *entry = info[@"PCCDocumentEntry"];
    void *previous = NULL;
    if (entry) {
      if (![entry isKindOfClass:NSDictionary.class] || ![entry[@"TAGDocumentButtons"] count]) return 2;
      int result = runDocument(argc, argv, [resources stringByAppendingPathComponent:@"entry"], entry, YES, &previous);
      if (result != nextDocument) return result;
    }
    int result = runDocument(argc, argv, resources, info, NO, &previous);
    retireWindow(&previous);
    return result;
  }
}
