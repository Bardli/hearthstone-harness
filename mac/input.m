// SPDX-FileCopyrightText: 2026 Bardli
// SPDX-License-Identifier: GPL-3.0-only

#import <Cocoa/Cocoa.h>
#import <CoreGraphics/CoreGraphics.h>
#import <unistd.h>
#import <poll.h>
#import <sys/stat.h>
static const char *hud;
static char stopFile[PATH_MAX], beatFile[PATH_MAX];
static BOOL permitted(void){
 if(!hud)return YES;
 struct stat st;
 if(access(stopFile,F_OK)==0 || stat(beatFile,&st))return NO;
 double age=NSDate.date.timeIntervalSince1970-st.st_mtimespec.tv_sec-st.st_mtimespec.tv_nsec/1e9;
 return age>=-1 && age<1 && !CGEventSourceKeyState(kCGEventSourceStateHIDSystemState,49);
}
extern void CGEventSetWindowLocation(CGEventRef,CGPoint);
static CGPoint loc(void){CGEventRef e=CGEventCreate(NULL);CGPoint p=CGEventGetLocation(e);CFRelease(e);return p;}
static pid_t front(void){return NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier;}
static void sendTo(pid_t pid,int win,CGPoint point,CGEventType t, CGRect rect){
 CGPoint p=CGPointMake(point.x+rect.origin.x,point.y+rect.origin.y);
 NSEvent *ev=[NSEvent mouseEventWithType:(NSEventType)t location:NSMakePoint(point.x,rect.size.height-point.y) modifierFlags:0 timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:win context:nil eventNumber:37 clickCount:t==kCGEventMouseMoved?0:1 pressure:t==kCGEventLeftMouseDown||t==kCGEventLeftMouseDragged?1:0];
 CGEventRef e=CGEventCreateCopy(ev.CGEvent);
 CGEventSetLocation(e,p);CGEventSetWindowLocation(e,point);
 CGEventSetIntegerValueField(e,kCGMouseEventWindowUnderMousePointer,win);
 CGEventSetIntegerValueField(e,kCGMouseEventWindowUnderMousePointerThatCanHandleThisEvent,win);
 CGEventPostToPid(pid,e); CFRelease(e);
}
static pid_t pid;
static int win;
static CGRect r;
static CGPoint previous;
static BOOL tracking;
static BOOL stable(void){
 if(!permitted()||front()!=pid||NSEvent.pressedMouseButtons)return NO;
 CGPoint p=loc();
 return !tracking || hypot(p.x-previous.x,p.y-previous.y)<=3;
}
static BOOL rectNow(CGRect *frame){
 for(NSDictionary*d in CFBridgingRelease(CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly,0))){
 if([d[@"kCGWindowOwnerPID"] intValue]!=pid||[d[@"kCGWindowLayer"] intValue]!=0)continue;
 CGRect t;
 if(!CGRectMakeWithDictionaryRepresentation((__bridge CFDictionaryRef)d[@"kCGWindowBounds"],&t)||t.size.width<750||t.size.height<480)continue;
 int n=[d[@"kCGWindowNumber"] intValue];
 if(win && win!=n)return NO;
 win=n; *frame=t; return YES;
 }return NO;
}
static BOOL ready(void){
 CGRect t;
 return stable()&&rectNow(&t)&&CGRectEqualToRect(t,r)&&CGRectContainsRect(CGDisplayBounds(CGMainDisplayID()),r)&&
 r.size.width==1512 && (r.size.height==887||r.size.height==886);
}
static BOOL move(CGPoint p,CGEventType t){
 if(!stable())return NO;
 CGPoint g={p.x+r.origin.x,p.y+r.origin.y};
 if(CGWarpMouseCursorPosition(g))return NO;
 previous=g;tracking=YES;
 sendTo(pid,win,p,t,r);return YES;
}
int main(int argc,char **argv){@autoreleasepool{
 hud=getenv("HS_HUD_DIR");
 if(hud){
   if(snprintf(stopFile,sizeof stopFile,"%s/stop",hud)>=sizeof stopFile ||
      snprintf(beatFile,sizeof beatFile,"%s/heartbeat",hud)>=sizeof beatFile)return 12;
   if(!permitted() && !(argc==2&&!strcmp(argv[1],"probe")))return 12;
 }
 if(argc==2&&!strcmp(argv[1],"activate")){[NSApplication sharedApplication];[NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];}
 NSArray *apps=[NSRunningApplication runningApplicationsWithBundleIdentifier:@"unity.Blizzard Entertainment.Hearthstone"];
 if(apps.count!=1){puts("missing_or_multiple_clients");return 2;}
 NSRunningApplication *a=apps.firstObject;
 pid=a.processIdentifier;
 if(argc==2&&!strcmp(argv[1],"activate")){
   [a activateWithOptions:0];usleep(750000);
 }else if(argc<2)return 2;
 if(!rectNow(&r)){puts("no_visible_window");return 3;}
 char id[120];
 snprintf(id,sizeof(id),"%d:%d:%.0f:%.0f:%.0f:%.0f",pid,win,r.origin.x,r.origin.y,r.size.width,r.size.height);
 if(argc==2){
 printf("{\"window\":\"%s\",\"launch\":%.3f,\"front\":%d,\"ready\":%d}\n",id,a.launchDate.timeIntervalSince1970,front()==pid,ready()&&CGPreflightPostEventAccess());return 0;
 }
 if(argc<4 || strcmp(argv[1],"--arm") || strcmp(id,argv[2])||!CGPreflightPostEventAccess()||!ready())return 4;
 BOOL opening=!strcmp(argv[3],"--mulligan");
 BOOL hand=!strcmp(argv[3],"--hand-shadow");
 int start=(opening||hand)?4:3;
 if(argc<=start)return 6;
 for(int i=start;i<argc;i++){
 if(hud)tracking=NO; // Inter-gesture cursor travel is allowed.
 if(!ready())return 5;
 int x,y,u,v,k=0;
 int n=sscanf(argv[i],"%d,%d,%d,%d%n",&x,&y,&u,&v,&k);
 if(opening&&n!=2)return 6;
 if(n==2){sscanf(argv[i],"%d,%d%n",&x,&y,&k);u=x;v=y;}
 if((n!=2&&n!=4)||argv[i][k]||x<2||x>=1510||y<32||y>=884||u<2||u>=1510||v<32||v>=884)return 6;
 CGPoint p={x,y},b={u,v};
 if(!move(p,kCGEventMouseMoved))return 7;
 if(hand && i==start){puts("hover");fflush(stdout);}
 usleep(opening?300000:84000);
 if(hand && i==start){
   // EOF, a stalled parent, or a rejected pre-press check can never authorize down.
   struct pollfd f={STDIN_FILENO,POLLIN,0}; char c;
   if(poll(&f,1,500)!=1||read(STDIN_FILENO,&c,1)!=1||c!='Y')return 11;
 }
 if(!ready())return 8;
 double down=NSDate.date.timeIntervalSince1970;
 sendTo(pid,win,p,kCGEventLeftMouseDown,r);usleep(opening?200000:84000);
 CGPoint last=p;
 if(n==4){
 for(int j=1;j<=12;j++){
 CGPoint q={round(p.x+(b.x-p.x)*j/12),round(p.y+(b.y-p.y)*j/12)};
 if(!move(q,kCGEventLeftMouseDragged)){sendTo(pid,win,last,kCGEventLeftMouseUp,r);return 9;}
 last=q;usleep(16000);}
 usleep(84000);}
 BOOL ok=stable();
 sendTo(pid,win,last,kCGEventLeftMouseUp,r);if(!ok)return 10;
 if(opening||hand)printf("%.6f %.6f\n",down,NSDate.date.timeIntervalSince1970);
 if(i+1<argc)usleep(opening?500000:220000);
 }
 return 0;
}}
