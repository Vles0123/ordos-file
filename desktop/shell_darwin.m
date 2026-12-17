//go:build darwin && cgo

#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
#include <string.h>

extern int NexusDeskStatus(void);
extern void NexusDeskToggle(void);

@interface NXShell : NSObject <NSApplicationDelegate, WKNavigationDelegate, NSWindowDelegate>
@property(strong) NSWindow *window;
@property(strong) WKWebView *web;
@property(strong) NSURL *page;
@property(strong) NSStatusItem *item;
@property(strong) NSMenuItem *toggle;
@property(strong) NSTimer *timer;
@property(assign) NSInteger phase;
@property(assign) BOOL probe;
@property(assign) int result;
@property(assign) int ticks;
@property(assign) BOOL probing;
@end

@implementation NXShell
- (void)show:(id)sender {
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
}
- (void)toggleSync:(id)sender { NexusDeskToggle(); }
- (void)stop:(id)sender {
    [self.timer invalidate];
    [NSApp stop:nil];
    NSEvent *event = [NSEvent otherEventWithType:NSEventTypeApplicationDefined location:NSZeroPoint modifierFlags:0 timestamp:0 windowNumber:0 context:nil subtype:0 data1:0 data2:0];
    [NSApp postEvent:event atStart:NO];
}
- (void)tick:(NSTimer *)sender {
    if (self.probe) {
        self.ticks++;
        if (self.ticks > 70) { [self stop:nil]; return; }
        if (!self.probing) {
            self.probing = YES;
            [self.web evaluateJavaScript:@"document.body?.dataset.ready === '1' && !!document.querySelector('#login') && !!document.styleSheets.length"
                         completionHandler:^(id result, NSError *err) {
                self.probing = NO;
                if (!err && [result boolValue]) {
                    self.result = 0;
                    printf("NexusDesk13: WKWebView ready, embedded UI and authenticated local API OK\n");
                    fflush(stdout);
                    [self stop:nil];
                }
            }];
        }
    }
    int st = NexusDeskStatus();
    if (st == -2) { [self stop:nil]; return; }
    if (st < 0 || st == self.phase || self.probe) return;
    self.phase = st;
    NSString *symbol = st == 1 ? @"arrow.up.circle.fill" : st == 2 ? @"pause.circle" : @"folder";
    NSString *text = st == 1 ? @"脉络 1.3 · 已开启归集" : st == 2 ? @"脉络 1.3 · 已暂停归集" : @"脉络桌面助手 1.3";
    self.item.button.image = [NSImage imageWithSystemSymbolName:symbol accessibilityDescription:text];
    self.item.button.toolTip = text;
    self.toggle.title = st == 2 ? @"继续归集" : @"暂停归集";
    self.toggle.enabled = st != 0;
}
- (void)installMenu {
    NSMenu *menu = [[NSMenu alloc] init];
    NSMenuItem *appItem = [[NSMenuItem alloc] init];
    [menu addItem:appItem];
    NSMenu *sub = [[NSMenu alloc] initWithTitle:@"脉络 1.3"];
    [sub addItemWithTitle:@"显示脉络桌面助手 1.3" action:@selector(show:) keyEquivalent:@"0"].target = self;
    [sub addItemWithTitle:@"隐藏脉络 1.3" action:@selector(hide:) keyEquivalent:@"h"];
    [sub addItem:[NSMenuItem separatorItem]];
    [sub addItemWithTitle:@"退出脉络桌面助手 1.3" action:@selector(terminate:) keyEquivalent:@"q"];
    [appItem setSubmenu:sub];
    NSMenuItem *editItem = [[NSMenuItem alloc] init];
    [menu addItem:editItem];
    NSMenu *edit = [[NSMenu alloc] initWithTitle:@"编辑"];
    [edit addItemWithTitle:@"撤销" action:@selector(undo:) keyEquivalent:@"z"];
    [edit addItem:[NSMenuItem separatorItem]];
    [edit addItemWithTitle:@"剪切" action:@selector(cut:) keyEquivalent:@"x"];
    [edit addItemWithTitle:@"复制" action:@selector(copy:) keyEquivalent:@"c"];
    [edit addItemWithTitle:@"粘贴" action:@selector(paste:) keyEquivalent:@"v"];
    [edit addItemWithTitle:@"全选" action:@selector(selectAll:) keyEquivalent:@"a"];
    [editItem setSubmenu:edit];
    NSMenuItem *winItem = [[NSMenuItem alloc] init];
    [menu addItem:winItem];
    NSMenu *win = [[NSMenu alloc] initWithTitle:@"窗口"];
    [win addItemWithTitle:@"最小化" action:@selector(performMiniaturize:) keyEquivalent:@"m"];
    [win addItemWithTitle:@"关闭窗口" action:@selector(performClose:) keyEquivalent:@"w"];
    [winItem setSubmenu:win];
    [NSApp setMainMenu:menu];

    self.item = [[NSStatusBar systemStatusBar] statusItemWithLength:NSVariableStatusItemLength];
    self.item.button.title = @" 脉络 1.3";
    self.item.button.imagePosition = NSImageLeft;
    NSMenu *status = [[NSMenu alloc] init];
    status.autoenablesItems = NO;
    [status addItemWithTitle:@"打开脉络桌面助手 1.3" action:@selector(show:) keyEquivalent:@""].target = self;
    self.toggle = [status addItemWithTitle:@"暂停归集" action:@selector(toggleSync:) keyEquivalent:@""];
    self.toggle.target = self;
    [status addItem:[NSMenuItem separatorItem]];
    [status addItemWithTitle:@"退出助手并停止归集" action:@selector(terminate:) keyEquivalent:@"q"].target = NSApp;
    self.item.menu = status;
}
- (void)applicationDidFinishLaunching:(NSNotification *)note {
    if (!self.probe) [self installMenu];
    self.phase = -1;
    NSRect frame = NSMakeRect(0,0,990,708);
    self.window = [[NSWindow alloc] initWithContentRect:frame styleMask:NSWindowStyleMaskTitled|NSWindowStyleMaskClosable|NSWindowStyleMaskResizable|NSWindowStyleMaskMiniaturizable backing:NSBackingStoreBuffered defer:NO];
    self.window.title = @"脉络桌面助手 1.3";
    self.window.minSize = NSMakeSize(680,570);
    self.window.releasedWhenClosed = NO;
    self.window.delegate = self;
    [self.window center];
    WKWebViewConfiguration *configuration = [[WKWebViewConfiguration alloc] init];
    configuration.websiteDataStore = [WKWebsiteDataStore nonPersistentDataStore];
    configuration.preferences.javaScriptCanOpenWindowsAutomatically = NO;
    self.web = [[WKWebView alloc] initWithFrame:frame configuration:configuration];
    self.web.navigationDelegate = self;
    self.web.allowsLinkPreview = NO;
    self.web.autoresizingMask = NSViewWidthSizable|NSViewHeightSizable;
    [self.window setContentView:self.web];
    [self.web loadRequest:[NSURLRequest requestWithURL:self.page]];
    if (!self.probe) [self show:nil];
    self.timer = [NSTimer scheduledTimerWithTimeInterval:(self.probe ? .2 : .45) target:self selector:@selector(tick:) userInfo:nil repeats:YES];
    [self tick:nil];
}
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    [self stop:nil];
    return NSTerminateCancel;
}
- (BOOL)applicationShouldHandleReopen:(NSApplication *)sender hasVisibleWindows:(BOOL)visible {
    [self show:nil]; return YES;
}
- (BOOL)windowShouldClose:(NSWindow *)sender { [sender orderOut:nil]; return NO; }
- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender { return NO; }
- (void)webViewWebContentProcessDidTerminate:(WKWebView *)view {
    [view loadRequest:[NSURLRequest requestWithURL:self.page]];
}
- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)action decisionHandler:(void (^)(WKNavigationActionPolicy))decisionHandler {
    NSURL *u = action.request.URL;
    BOOL local = [u.scheme isEqualToString:self.page.scheme] && [u.host isEqualToString:self.page.host] && [u.port isEqual:self.page.port] && [u.path isEqualToString:@"/"];
    decisionHandler(local ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
}
@end

int nexusDeskMain(const char *url, int probe) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:probe ? NSApplicationActivationPolicyAccessory : NSApplicationActivationPolicyRegular];
        NXShell *shell = [[NXShell alloc] init];
        shell.page = [NSURL URLWithString:[NSString stringWithUTF8String:url]];
        shell.probe = probe;
        shell.result = probe ? 1 : 0;
        [NSApp setDelegate:shell];
        [NSApp run];
        [shell.timer invalidate];
        if (shell.item) [[NSStatusBar systemStatusBar] removeStatusItem:shell.item];
        return shell.result;
    }
}
char *nexusPick(void) {
    __block char *answer = NULL;
    dispatch_sync(dispatch_get_main_queue(), ^{
        @autoreleasepool {
            NSOpenPanel *panel = [NSOpenPanel openPanel];
            panel.title = @"选择企业授权的项目文件夹";
            panel.prompt = @"选择项目目录";
            panel.canChooseDirectories = YES;
            panel.canChooseFiles = NO;
            panel.canCreateDirectories = YES;
            panel.allowsMultipleSelection = NO;
            panel.resolvesAliases = NO;
            if ([panel runModal] == NSModalResponseOK && panel.URL.isFileURL)
                answer = strdup(panel.URL.path.UTF8String);
        }
    });
    return answer;
}
