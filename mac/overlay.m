// SPDX-FileCopyrightText: 2026 Bardli
// SPDX-License-Identifier: GPL-3.0-only

// Click-through status panel. Only the Space key is queried. No screen capture.
#import <Cocoa/Cocoa.h>
#import <Carbon/Carbon.h>
#import <QuartzCore/QuartzCore.h>
#import <unistd.h>

static NSString *base, *stopPath, *beatPath, *viewPath;
static NSPanel *panel;
static NSTextField *title, *summary, *history, *hint;
static BOOL stopped;
static EventHotKeyRef space;
static NSColor *tone(int rgb) {
    return [NSColor colorWithSRGBRed:((rgb>>16)&255)/255. green:((rgb>>8)&255)/255. blue:(rgb&255)/255. alpha:1];
}
static NSTextField *label(CGFloat y,CGFloat h,CGFloat size,NSFontWeight weight, int color) {
    NSTextField *t=[NSTextField labelWithString:@""];
    t.frame=NSMakeRect(12,y,228,h);
    t.font=[NSFont systemFontOfSize:size weight:weight]; t.textColor=tone(color);
    t.lineBreakMode=NSLineBreakByTruncatingTail;
    [panel.contentView addSubview:t]; return t;
}
static void stopNow(void){
    if(stopped)return;
    stopped=YES;
    [@"space\n" writeToFile:stopPath atomically:YES encoding:NSUTF8StringEncoding error:NULL];
    unlink(beatPath.fileSystemRepresentation);
    if(space){UnregisterEventHotKey(space);space=NULL;}
    title.textColor=tone(0xFFB491);
    title.stringValue=@"●  已停手    /    SPACE";
    hint.stringValue=@"已锁定  ·  在 Codex 中说「继续」";
}
static OSStatus onSpace(EventHandlerCallRef handler,EventRef event,void *ctx){
    EventHotKeyID key={0};
    if(GetEventParameter(event,kEventParamDirectObject,typeEventHotKeyID,NULL,sizeof key,NULL,&key)==noErr
        &&key.signature=='HsSp' && key.id==1){stopNow();return noErr;}
    return eventNotHandledErr;
}
static void refresh(void) {
    NSFileManager *fm=NSFileManager.defaultManager;
    if([fm fileExistsAtPath:[base stringByAppendingPathComponent:@"close"]]){[NSApp terminate:nil];return;}
    if([fm fileExistsAtPath:stopPath])stopNow();
    NSRunningApplication *front=NSWorkspace.sharedWorkspace.frontmostApplication;
    BOOL active=[front.bundleIdentifier isEqualToString:@"unity.Blizzard Entertainment.Hearthstone"];
    if(!active && space){UnregisterEventHotKey(space);space=NULL;}
    if(active && !stopped && !space){
        EventHotKeyID key={'HsSp',1};
        RegisterEventHotKey(kVK_Space,0,key,GetApplicationEventTarget(),0,&space);
    }
    if(!stopped){
        if(!CGPreflightListenEventAccess()||CGEventSourceKeyState(kCGEventSourceStateHIDSystemState,kVK_Space))stopNow();
        else [@"ok" writeToFile:beatPath atomically:YES encoding:NSUTF8StringEncoding error:NULL];
    }
    if(!active){[panel orderOut:nil];return;}
    CGRect r=CGRectZero;
    for(NSDictionary *d in CFBridgingRelease(CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly,0))){
        if([d[@"kCGWindowOwnerPID"] intValue]==front.processIdentifier && [d[@"kCGWindowLayer"] intValue]==0
           && CGRectMakeWithDictionaryRepresentation((__bridge CFDictionaryRef)d[@"kCGWindowBounds"],&r)
           && r.size.width>740 && r.size.height>450)break;
        r=CGRectZero;
    }
    if(CGRectIsEmpty(r)){[panel orderOut:nil];return;}
    NSPoint pos=NSMakePoint(r.origin.x+12, NSMaxY(NSScreen.screens.firstObject.frame)-r.origin.y-43);
    [panel setFrameTopLeftPoint:pos];
    if(!panel.isVisible)[panel orderFrontRegardless];
    if(!stopped){
        title.stringValue=@"●  CODEX    /    炉石指令台";
        hint.stringValue=@"空格停手   ·   鼠标可穿透";
    }
    NSData *bytes=[NSData dataWithContentsOfFile:viewPath];
    NSDictionary *data=bytes?[NSJSONSerialization JSONObjectWithData:bytes options:0 error:NULL]:nil;
    summary.stringValue=data[@"status"]?:@"等待读取本局";
    NSArray *lines=data[@"lines"]?:@[];
    history.stringValue=[lines componentsJoinedByString:@"\n"];
}
int main(int argc,char **argv){@autoreleasepool{
    if(argc<2)return 2;
    base=[NSString stringWithUTF8String:argv[1]];
    stopPath=[base stringByAppendingPathComponent:@"stop"];
    beatPath=[base stringByAppendingPathComponent:@"heartbeat"];
    viewPath=[base stringByAppendingPathComponent:@"view.json"];
    if(access(stopPath.fileSystemRepresentation,F_OK)==0||!CGPreflightListenEventAccess())return 3;
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
    panel=[[NSPanel alloc] initWithContentRect:NSMakeRect(0,0,252,152)
        styleMask:NSWindowStyleMaskBorderless|NSWindowStyleMaskNonactivatingPanel
        backing:NSBackingStoreBuffered defer:NO];
    panel.level=NSFloatingWindowLevel;
    panel.hidesOnDeactivate=NO;panel.ignoresMouseEvents=YES;
    panel.collectionBehavior=NSWindowCollectionBehaviorCanJoinAllSpaces|NSWindowCollectionBehaviorFullScreenAuxiliary|NSWindowCollectionBehaviorIgnoresCycle;
    panel.opaque=NO;panel.backgroundColor=NSColor.clearColor;panel.hasShadow=YES;
    panel.contentView.wantsLayer=YES;
    CALayer *layer=panel.contentView.layer;
    layer.cornerRadius=11;layer.backgroundColor=[tone(0x101923) colorWithAlphaComponent:.88].CGColor;
    layer.borderWidth=1;layer.borderColor=[tone(0xB9E4FF) colorWithAlphaComponent:.24].CGColor;
    title=label(123,19,12,NSFontWeightSemibold,0x83E7C1);
    summary=label(98,23,15,NSFontWeightSemibold,0xFFFFFF);
    history=label(34,62,12,NSFontWeightRegular,0xDDE7F7);
    history.maximumNumberOfLines=4;
    history.cell.wraps=YES;
    hint=label(9,17,11,NSFontWeightMedium,0xB0C2D8);
    EventTypeSpec type={kEventClassKeyboard,kEventHotKeyPressed};
    if(InstallApplicationEventHandler(onSpace,1,&type,NULL,NULL)!=noErr)return 5;
    if(argc==3 && !strcmp(argv[2],"--test-stop")){
        EventRef e=NULL;
        CreateEvent(NULL,kEventClassKeyboard,kEventHotKeyPressed,0,kEventAttributeNone,&e);
        EventHotKeyID key={'HsSp',1};
        SetEventParameter(e,kEventParamDirectObject,typeEventHotKeyID,sizeof key,&key);
        onSpace(NULL,e,NULL);ReleaseEvent(e);
        return stopped && !access(stopPath.fileSystemRepresentation,F_OK)?0:6;
    }
    refresh();
    [NSTimer scheduledTimerWithTimeInterval:.01 repeats:YES block:^(NSTimer *timer){
        if(!stopped && CGEventSourceKeyState(kCGEventSourceStateHIDSystemState,kVK_Space))stopNow();
    }];
    [NSTimer scheduledTimerWithTimeInterval:.17 repeats:YES block:^(NSTimer *timer){refresh();}];
    [NSApp run];return 0;
}}
