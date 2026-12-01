#include <Arduino_GigaDisplay_GFX.h>
#include <Arduino_GigaDisplayTouch.h>
#include <Adafruit_NeoPixel.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
GigaDisplay_GFX d;
Arduino_GigaDisplayTouch touch;
const int LED=3, PIEZO=8;
constexpr uint8_t JARVIS_STRIP_PIN = 6;
constexpr uint16_t JARVIS_STRIP_PIXELS = 5;
constexpr uint8_t JARVIS_STRIP_MAX = 10;
// The D6 strip stays reactive on every screen.
uint8_t stripRed = 0, stripGreen = 128, stripBlue = 255;
uint8_t stripBrightness = 100;
Adafruit_NeoPixel jarvisStrip(JARVIS_STRIP_PIXELS, JARVIS_STRIP_PIN, NEO_GRB + NEO_KHZ800);
const uint16_t BG=0xF7BE, WHITE=0xFFFF, INK=0x18E3, GRAY=0x8410, BLUE=0x049F, TRACK=0xE71C, DARK=0x0843, CYAN=0x4EFF;
enum Mode { HOME, LIVE, SONGS, JARVIS, CANVAS };
Mode mode=HOME;
struct Note {int hz, ms;};
const Note jingle[]={{659,250},{659,250},{659,500},{659,250},{659,250},{659,500},{659,250},{784,250},{523,375},{587,125},{659,750},{698,250},{698,250},{698,375},{698,125},{698,250},{659,250},{659,250},{659,125},{659,125},{587,250},{587,250},{659,250},{587,500},{784,500},{659,250},{659,250},{659,500},{659,250},{659,250},{659,500},{659,250},{784,250},{523,375},{587,125},{659,750},{698,250},{698,250},{698,375},{698,125},{698,250},{659,250},{659,250},{659,125},{659,125},{784,250},{784,250},{698,250},{587,250},{523,750}};
const Note twinkle[]={{262,350},{262,350},{392,350},{392,350},{440,350},{440,350},{392,700},{349,350},{349,350},{330,350},{330,350},{294,350},{294,350},{262,700},{392,350},{392,350},{349,350},{349,350},{330,350},{330,350},{294,700},{392,350},{392,350},{349,350},{349,350},{330,350},{330,350},{294,700},{262,350},{262,350},{392,350},{392,350},{440,350},{440,350},{392,700},{349,350},{349,350},{330,350},{330,350},{294,350},{294,350},{262,700}};
const Note ode[]={{330,300},{330,300},{349,300},{392,300},{392,300},{349,300},{330,300},{294,300},{262,300},{262,300},{294,300},{330,300},{330,450},{294,150},{294,600},{330,300},{330,300},{349,300},{392,300},{392,300},{349,300},{330,300},{294,300},{262,300},{262,300},{294,300},{330,300},{294,450},{262,150},{262,600}};
struct Song {const char* name; const Note* notes; int count;};
constexpr int MAX_GENERATED_NOTES = 32;
const Note birthday[] = {{262,225},{262,75},{294,300},{262,300},{349,300},{330,600},
  {262,225},{262,75},{294,300},{262,300},{392,300},{349,600},
  {262,225},{262,75},{523,300},{440,300},{349,300},{330,300},{294,600},
  {466,225},{466,75},{440,300},{349,300},{392,300},{349,900}};
constexpr int GENERATED_SONG = 4;
Note generated[MAX_GENERATED_NOTES];
Note staged[MAX_GENERATED_NOTES];
int expectedNotes = 0, stagedCount = 0, stagedDuration = 0;
Song songs[]={{"Jingle Bells",jingle,sizeof(jingle)/sizeof(Note)},{"Twinkle Twinkle",twinkle,sizeof(twinkle)/sizeof(Note)},{"Ode to Joy",ode,sizeof(ode)/sizeof(Note)},{"Happy Birthday",birthday,sizeof(birthday)/sizeof(Note)},{"JARVIS melody",generated,0}};
int song=-1, idx=0, pitch=0, bright=0, level=0, lastHz=-1,lastLED=-1;
bool paused=false, muted=false, ledEnabled=true, awake=false, reactive=true, ready=false, held=false;
unsigned long noteAt=0, pauseAt=0, lastFrame=0,lastHost=0, bootAt=0;
bool booting=false; int brush=3;
const uint16_t palette[]={INK,BLUE,0xA31F,0xF82C,0x35E9,0xFC60,WHITE};
unsigned long canvasRevision=0;
char line[100]; unsigned int used=0; bool overflow=false;
void textAt(int x,int y,const String &s,int size,uint16_t color){d.setCursor(x,y);d.setTextSize(size);d.setTextColor(color);d.print(s);}
void card(int x,int y,int w,int h,uint16_t c=WHITE){d.fillRoundRect(x+2,y+3,w,h,16,TRACK);d.fillRoundRect(x,y,w,h,16,c);}
void button(int x,int y,int w,int h,const String &s,uint16_t c=BLUE){d.fillRoundRect(x,y,w,h,12,c);textAt(x+12,y+(h-16)/2,s,2,WHITE);}
bool hit(int x,int y,int a,int b,int w,int h){return x>=a&&x<a+w&&y>=b&&y<b+h;}
String noteName(int hz){if(hz<=0)return "--";const char* names[]={"C","C#","D","D#","E","F","F#","G","G#","A","A#","B"};int n=round(69+12*log2(hz/440.0));return String(names[(n%12+12)%12])+String((int)floor(n/12.0)-1);}
void stopSong(){song=-1;idx=0;paused=false;}
void header(const char* title){button(20,18,90,42,"Home");textAt(130,26,title,3,INK);}
void drawPlayer(){d.fillRect(30,325,740,130,BG);card(30,325,740,125);textAt(48,343,"NOW PLAYING",1,GRAY);textAt(48,365,song<0?String("Choose a song"):String(songs[song].name),3,INK);button(545,345,105,42,paused?"Resume":"Pause");button(660,345,90,42,"Stop");d.fillRoundRect(48,420,700,8,4,TRACK);}
#include "JarvisPanel.h"
#include "AirCanvas.h"
#include "GigaMic.h"

void screen(){d.fillScreen(mode==JARVIS?DARK:BG);
 if(mode==HOME){textAt(28,25,"Studio",5,INK);textAt(30,75,"Motion. Music. Intelligence.",2,GRAY);const char* titles[]={"Gesture Music","Song Library","JARVIS","Air Canvas"};const char* subs[]={"Live hand instrument","Four songs with play controls","Voice and sound control","Draw with your fingers"};uint16_t colors[]={BLUE,0xA31F,0x1470,0xF82C};for(int i=0;i<4;i++){int x=28+(i%2)*378,y=125+(i/2)*165;card(x,y,366,148);d.fillRoundRect(x+18,y+18,48,48,12,colors[i]);textAt(x+31,y+29,String(i+1),3,WHITE);textAt(x+18,y+78,titles[i],3,INK);textAt(x+18,y+114,subs[i],1,GRAY);}}
 if(mode==LIVE){header("Gesture Music");button(510,18,120,42,muted?"Muted":"Audio");button(645,18,135,42,ledEnabled?"LED On":"LED Off");for(int i=0;i<3;i++)card(28+i*250,100,236,140);textAt(48,120,"FREQUENCY",2,GRAY);textAt(298,120,"NOTE",2,GRAY);textAt(548,120,"LIGHT",2,GRAY);card(28,260,744,190);textAt(48,280,"Signal visualization",2,INK);}
 if(mode==SONGS){
   header("Song Library");
   for(int i=0;i<GENERATED_SONG;i++){
     int x=28+(i%2)*378, y=90+(i/2)*112;
     card(x,y,366,96);
     textAt(x+16,y+38,songs[i].name,2,INK);
     button(x+266,y+29,82,38,"Play");
   }
   drawPlayer();
 }
 if(mode==JARVIS)drawJarvisPanel();
 if(mode==CANVAS)drawAirCanvas();
}
void switchMode(Mode m){
  if(mode==CANVAS){finishAirStrokes();keepHandwriting();saveCanvasIfDirty();}
  for (auto& pen : pens) pen.wave.reset();
  stopSong();booting=false;mode=m;screen();
}
void startSong(int n){if(n<0||n>GENERATED_SONG||songs[n].count==0)return;if(mode!=SONGS)switchMode(SONGS);song=n;idx=0;paused=false;noteAt=millis();drawPlayer();}
void wake(){if(mode!=JARVIS)switchMode(JARVIS);awake=true;booting=true;bootAt=millis();ledEnabled=true;screen();}
void sleepJarvis(){awake=false;booting=false;if(mode==JARVIS)screen();}
void clearCanvas() {
  if (mode != CANVAS) return;
  ++canvasRevision;
  writingGroup = false;
  for (auto& pen : pens) pen.down = false;
  d.fillRect(CANVAS_X, CANVAS_Y, CANVAS_W, CANVAS_H, WHITE);
  canvasDirty = true;
  if (handwritingMode) showHandwritingStatus("Write letters or numbers, then pause");
}

void AirStroke::draw(int x, int y) {
  x=constrain(x,CANVAS_X+brush,CANVAS_X+CANVAS_W-1-brush);
  y=constrain(y,CANVAS_Y+brush,CANVAS_Y+CANVAS_H-1-brush);
  const int span=max(abs(x-last.x),abs(y-last.y));
  if (down && span==0) return;
  if (down && span>=145) finish();
  trackStroke(x,y);
  if (down) drawInkLine(last,{x,y},brush,ink);
  else d.fillCircle(x,y,brush,ink);
  ++canvasRevision;
  last={x,y};
  down=true;
}

void drawHands(const int x[2], const int y[2], const char state[2]) {
  if (mode != CANVAS) return;
  const bool drawing = state[0]=='D' || state[1]=='D';
  bool clearByWave = false;
  for (int i=0; i<2; ++i) {
    if (state[i]!='D') pens[i].finish();
    if (drawing) pens[i].wave.reset();
    else if (state[i]=='P' && pens[i].wave.observe(x[i],millis())) clearByWave = true;
  }
  if (clearByWave) {
    clearCanvas();
    showHandwritingStatus("Canvas cleared by wave");
  }
  for (int i=0; i<2; ++i) {
    if (state[i]=='D') pens[i].draw(x[i],y[i]);
  }
  const AirStroke& a = pens[0];
  const AirStroke& b = pens[1];
  // Snapping restores the rectangle behind a stroke. Preserve both colors
  // as ink when that restoration would also erase the other live stroke.
  if (a.down && b.down && (handwritingMode ||
      (a.strokeLeft<=b.strokeRight && b.strokeLeft<=a.strokeRight &&
       a.strokeTop<=b.strokeBottom && b.strokeTop<=a.strokeBottom))) {
    pens[0].keepInk = pens[1].keepInk = true;
    if (handwritingMode) keepHandwriting();
  }
}
void command(const char* s) {
  if (!strcmp(s,"STRIP_REACTIVE")) return;
  if (!strcmp(s,"PANEL")) {switchMode(JARVIS); return;}
if(!strcmp(s,"WAKE"))wake();else if(!strcmp(s,"SLEEP"))sleepJarvis();else if(!strcmp(s,"LIGHT_ON")){ledEnabled=true;if(mode==JARVIS){reactive=false;awake=true;screen();}}else if(!strcmp(s,"LIGHT_OFF")){ledEnabled=false;if(mode==JARVIS)screen();}else if(!strcmp(s,"MUTE")||!strcmp(s,"UNMUTE")){muted=!strcmp(s,"MUTE");if(mode==JARVIS||mode==LIVE)screen();}else if(!strcmp(s,"LIVE"))switchMode(LIVE);else if(!strcmp(s,"CANVAS"))switchMode(CANVAS);else if(!strcmp(s,"CLEAR")){if(mode!=CANVAS)switchMode(CANVAS);clearCanvas();}else if(!strcmp(s,"STOP")){stopSong();if(mode==SONGS)drawPlayer();}else if(!strcmp(s,"JINGLE"))startSong(0);else if(!strcmp(s,"TWINKLE"))startSong(1);else if(!strcmp(s,"ODE"))startSong(2);else if(!strcmp(s,"BIRTHDAY"))startSong(3);else if(!strcmp(s,"HOME"))switchMode(HOME);}

void drawFromJarvis(const char* packet) {
  if (!strcmp(packet, "D,B")) {
    if (mode != CANVAS) switchMode(CANVAS);
    else clearCanvas();
    return;
  }
  if (mode != CANVAS) return;
  ++canvasRevision;
  canvasDirty=true;
  char kind;
  int x1, y1, x2, y2, x3, y3, color;
  if (sscanf(packet, "D,%c,%d,%d,%d,%d,%d,%d,%d", &kind, &x1, &y1, &x2, &y2,
             &x3, &y3, &color) == 8 && strchr("TPUSW",kind)) {
    if (x1 < 0 || x1 > 759 || x2 < 0 || x2 > 759 || x3 < 0 || x3 > 759 ||
        y1 < 0 || y1 > 314 || y2 < 0 || y2 > 314 || y3 < 0 || y3 > 314 ||
        color < 0 || color > 65535) return;
    if (kind == 'T') d.drawTriangle(x1+20,y1+80,x2+20,y2+80,x3+20,y3+80,color);
    else if (kind == 'P') d.fillTriangle(x1+20,y1+80,x2+20,y2+80,x3+20,y3+80,color);
    else if (kind == 'W') {
      if (x3<1 || x3>16 || min(x1,x2)<x3 || 759-max(x1,x2)<x3 ||
          min(y1,y2)<x3 || 314-max(y1,y2)<x3) return;
      drawInkLine({x1+20,y1+80},{x2+20,y2+80},x3,color);
    } else {
      const int w=abs(x2-x1)+1, h=abs(y2-y1)+1;
      if (x3<1 || x3>min(w,h)/2) return;
      if (kind=='U') d.drawRoundRect(min(x1,x2)+20,min(y1,y2)+80,w,h,x3,color);
      else d.fillRoundRect(min(x1,x2)+20,min(y1,y2)+80,w,h,x3,color);
    }
    return;
  }
  if (sscanf(packet, "D,%c,%d,%d,%d,%d,%d", &kind, &x1, &y1, &x2, &y2, &color) != 6 ||
      x1 < 0 || x1 > 759 || x2 < 0 || x2 > 759 ||
      y1 < 0 || y1 > 314 || y2 < 0 || y2 > 314 ||
      color < 0 || color > 65535) return;
  if (kind == 'C' || kind == 'O') {
    if (x2 < 1 || x1-x2 < 0 || x1+x2 > 759 || y1-x2 < 0 || y1+x2 > 314) return;
    if (kind == 'C') d.drawCircle(x1+20,y1+80,x2,color);
    else d.fillCircle(x1+20,y1+80,x2,color);
    return;
  }
  if (kind=='E' || kind=='Q') {
    if (x2<1 || y2<1 || x1-x2<0 || x1+x2>759 || y1-y2<0 || y1+y2>314) return;
    if (kind=='E') d.drawEllipse(x1+20,y1+80,x2,y2,color);
    else d.fillEllipse(x1+20,y1+80,x2,y2,color);
    return;
  }
  x1 += 20;
  x2 += 20;
  y1 += 80;
  y2 += 80;
  if (kind == 'L') {
    d.drawLine(x1, y1, x2, y2, color);
  } else if (kind == 'R' || kind == 'F') {
    int x = min(x1, x2), y = min(y1, y2);
    int w = abs(x2 - x1) + 1, h = abs(y2 - y1) + 1;
    if (kind == 'R') d.drawRect(x, y, w, h, color);
    else d.fillRect(x, y, w, h, color);
  }
}
constexpr int MAX_CANVAS_SHAPES=96;
char stagedCanvas[MAX_CANVAS_SHAPES][sizeof(line)];
unsigned long canvasEditId=0, canvasEditRevision=0;
bool canvasEditAppend=false;
int canvasExpected=0, canvasReceived=0;

void canvasResult(unsigned long request, int status) {
  Serial.print("C,RESULT,");
  Serial.print(request);
  Serial.print(',');
  Serial.println(status);
}

void exchangeCanvas() {
  unsigned long id, revision;
  int count;
  if (!strcmp(line,"C,PENS")) {
    sendPenColors();
  } else if (sscanf(line,"C,U,%d",&count)==1) {
    const char* status[]={"", "AI refining...", "AI refinement applied", "Canvas is blank",
                          "Canvas changed. Retry AI refine", "AI unavailable. Your work is safe",
                          "Connect Studio in online mode"};
    if (mode==CANVAS && count>=1 && count<int(sizeof(status)/sizeof(status[0])))
      showHandwritingStatus(status[count]);
  } else if (!strncmp(line,"C,T,",4)) {
    const char* text=strchr(line+4,',');
    if (mode==CANVAS && text && sscanf(line+4,"%lu",&revision)==1) applyHandwriting(revision,text+1);
  } else if (sscanf(line,"C,O,%lu",&id)==1) {
    if (mode!=CANVAS) switchMode(CANVAS);
    canvasResult(id,cleanAirCanvas());
  } else if (sscanf(line,"C,W,%lu,%lu",&id,&revision)==2) {
    if (mode!=CANVAS || !handwritingMode || !writingGroup || !writingSent || pensDown() ||
        revision!=canvasRevision) {
      canvasResult(id,0);
      return;
    }
    const int width=writingRight-writingLeft+1, height=writingBottom-writingTop+1;
    uint8_t row[CANVAS_W];
    Serial.print("C,INK,");
    Serial.print(id);
    Serial.print(',');
    Serial.print(width);
    Serial.print(',');
    Serial.println(height);
    for (int y=writingTop; y<=writingBottom; ++y) {
      for (int x=0; x<width; ++x) row[x]=d.getPixel(writingLeft+x,y)==WHITE?255:0;
      Serial.write(row,width);
    }
  } else if (sscanf(line,"C,K,%lu",&id)==1) {
    canvasResult(id,1);
  } else if (sscanf(line,"C,S,%lu",&id)==1) {
    if (mode!=CANVAS && !savedCanvas) {
      canvasResult(id,0);
      return;
    }
    Serial.print("C,IMAGE,");
    Serial.print(id);
    Serial.print(',');
    Serial.println(canvasRevision);
    uint16_t row[380];
    for (int y=80; y<395; y+=2) {
      for (int x=0; x<380; ++x) {
        const int left=20+2*x;
        row[x]=WHITE;
        for (int yy=y; yy<min(y+2,395); ++yy) {
          for (int xx=left; xx<left+2; ++xx) {
            const uint16_t pixel=mode==CANVAS ? d.getPixel(xx,yy) :
                                 savedCanvas[(yy-CANVAS_Y)*CANVAS_W+xx-CANVAS_X];
            if (pixel!=WHITE) row[x]=pixel;
          }
        }
      }
      Serial.write(reinterpret_cast<const uint8_t*>(row),sizeof(row));
    }
  } else if (sscanf(line,"C,B,%lu,%lu,%d",&id,&revision,&count)==3 ||
             sscanf(line,"C,A,%lu,%lu,%d",&id,&revision,&count)==3 ||
             sscanf(line,"C,N,%lu,%d",&id,&count)==2) {
    canvasEditId=id;
    canvasEditAppend=line[2]=='A';
    canvasEditRevision=line[2]=='N' ? canvasRevision : revision;
    canvasExpected=count>0 && count<=MAX_CANVAS_SHAPES ? count : 0;
    canvasReceived=0;
  } else if (!strncmp(line,"C,F,",4)) {
    if (canvasReceived<canvasExpected) {
      snprintf(stagedCanvas[canvasReceived++],sizeof(line),"D,%s",line+4);
    } else {
      canvasExpected=0;
    }
  } else if (sscanf(line,"C,E,%lu",&id)==1 && id==canvasEditId) {
    const bool accepted=canvasExpected && canvasReceived==canvasExpected &&
                        canvasRevision==canvasEditRevision && !pensDown();
    if (accepted) {
      if (mode!=CANVAS) switchMode(CANVAS);
      d.startBuffering();
      if (canvasEditAppend) keepHandwriting();
      else clearCanvas();
      for (int i=0; i<canvasReceived; ++i) drawFromJarvis(stagedCanvas[i]);
      d.endBuffering();
    }
    canvasExpected=0;
    canvasResult(id,accepted?1:0);
  }
}

void receiveMelody() {
  int count, hz, ms;
  if (sscanf(line, "M,B,%d", &count) == 1) {
    stagedCount = stagedDuration = 0;
    expectedNotes = count > 0 && count <= MAX_GENERATED_NOTES ? count : 0;
  } else if (sscanf(line, "M,N,%d,%d", &hz, &ms) == 2) {
    if (stagedCount >= expectedNotes || (hz != 0 && (hz < 130 || hz > 3500)) ||
        ms < 40 || ms > 1200 || stagedDuration + ms > 15000) {
      expectedNotes = 0;
      return;
    }
    staged[stagedCount++] = {hz, ms};
    stagedDuration += ms;
  } else if (!strcmp(line, "M,P") && expectedNotes && stagedCount == expectedNotes) {
    memcpy(generated, staged, stagedCount * sizeof(Note));
    songs[GENERATED_SONG].count = stagedCount;
    expectedNotes = 0;
    startSong(GENERATED_SONG);
  }
}
void setStripFromSerial() {
  int red, green, blue, brightness;
  if (sscanf(line, "L,%d,%d,%d,%d", &red, &green, &blue, &brightness) != 4 ||
      red < 0 || red > 255 || green < 0 || green > 255 ||
      blue < 0 || blue > 255 || brightness < 0 || brightness > 100) return;
  stripRed = red;
  stripGreen = green;
  stripBlue = blue;
  stripBrightness = brightness;
}
void parse(){
  if (!strncmp(line,"P,",2)) {handleGigaMic(line);return;}
  if (!strncmp(line,"C,",2)) {exchangeCanvas(); return;}
  if (!strncmp(line,"J,",2)) {
    int state, volume;
    if (sscanf(line,"J,%d,%d",&state,&volume)==2 && state>=0 && state<=4) {
      voiceAt=millis();
      voiceSeen=true;
      voiceState=state;
      voiceVolume=constrain(volume,0,255);
    }
    return;
  }
  if (!strncmp(line, "L,", 2)) {setStripFromSerial(); return;}
  if (!strncmp(line, "M,", 2)) {receiveMelody(); return;}
  if (!strncmp(line, "D,", 2)) {drawFromJarvis(line); return;}
  int a,b,rawX[2]={},rawY[2]={}, micLevel;
  char secondary='U';
  const int fields = sscanf(line,"H,%d,%d,%d,%d,%d,%d,%d,%c",
                            &a,&b,&rawX[0],&rawY[0],&micLevel,&rawX[1],&rawY[1],&secondary);
  if (fields==5 || fields==8) {
    pitch=constrain(a,0,5000);bright=constrain(b,0,255);level=constrain(micLevel,0,255);lastHost=millis();
    const char* primary = strrchr(line, ',') + 1;
    const char state[] = { !strcmp(primary,"DOWN")?'D':!strcmp(primary,"PALM")?'P':'U', secondary };
    for (int i=0; i<2; ++i) {
      rawX[i]=CANVAS_X+constrain(rawX[i],0,1000)*(CANVAS_W-1)/1000;
      rawY[i]=CANVAS_Y+constrain(rawY[i],0,1000)*(CANVAS_H-1)/1000;
    }
    drawHands(rawX,rawY,state);
  }else if(!strncmp(line,"V,",2))command(line+2);else if(sscanf(line,"%d,%d",&a,&b)==2){pitch=constrain(a,0,5000);bright=constrain(b,0,255);lastHost=millis();}}
void serialInput(){while(Serial.available()){char c=Serial.read();if(c=='\n'){if(!overflow){line[used]=0;parse();}used=0;overflow=false;}else if(c!='\r'){if(used<sizeof(line)-1)line[used++]=c;else overflow=true;}}}
void handleTouch(){if(!ready)return;GDTpoint_t p[5];bool down=touch.getTouchPoints(p)>0;if(down&&!held){int x=p[0].y,y=479-p[0].x;
 if(mode==HOME){for(int i=0;i<4;i++)if(hit(x,y,28+(i%2)*378,125+(i/2)*165,366,148)){switchMode((Mode)(i+1));break;}}
 else if(mode==JARVIS?jarvisHit(x,y,HUD_HOME):hit(x,y,20,18,90,42))switchMode(HOME);
 else if(mode==LIVE){if(hit(x,y,510,18,120,42)){muted=!muted;screen();}else if(hit(x,y,645,18,135,42)){ledEnabled=!ledEnabled;screen();}}
 else if(mode==SONGS){for(int i=0;i<GENERATED_SONG;i++)if(hit(x,y,294+(i%2)*378,119+(i/2)*112,82,38))startSong(i);if(hit(x,y,545,345,105,42)&&song>=0){if(paused)noteAt+=millis()-pauseAt;else pauseAt=millis();paused=!paused;drawPlayer();}if(hit(x,y,660,345,90,42)){stopSong();drawPlayer();}}
 else if(mode==JARVIS){
   if(jarvisHit(x,y,HUD_LISTEN))Serial.println("J,LISTEN");
   else if(jarvisHit(x,y,HUD_PIEZO)){
     muted=!muted;
     hudButton(HUD_PIEZO,muted?"Piezo off":"Piezo on",HUD_EDGE);
   } else if(jarvisHit(x,y,HUD_LED)){
     ledEnabled=!ledEnabled;
     hudButton(HUD_LED,ledEnabled?"D3 LED on":"D3 LED off",HUD_EDGE);
   }
 }
 else if(mode==CANVAS){
   if(hit(x,y,CANVAS_PEN_X,18,80,42)){
     selectedPen=1-selectedPen;
     drawCanvasTools();
   } else if(hit(x,y,CANVAS_MODE_X,18,110,42)){
     finishAirStrokes();
     keepHandwriting();
     if(handwritingMode){handwritingMode=false;smartShapes=false;}
     else if(smartShapes){handwritingMode=true;}
     else{smartShapes=true;}
     showHandwritingStatus(handwritingMode?"Write, then pause to convert":smartShapes?"Shape snapping enabled":"Freehand ink");
     drawCanvasTools();
   } else if(hit(x,y,CANVAS_REFINE_X,18,139,42)){
     finishAirStrokes();
     if(!lastHost || millis()-lastHost>1500)showHandwritingStatus("Start Studio on your Mac");
     else if(strcmp(handwritingStatus,"AI refining...")){
       showHandwritingStatus("Waiting for Studio...");
       Serial.println("C,REFINE");
     }
   } else if(hit(x,y,CANVAS_CLEAR_X,18,108,42)) {
     clearCanvas();
     showHandwritingStatus("Canvas cleared");
   } else if(hit(x,y,656,426,118,40)){
     finishAirStrokes();
     brush=brush<=3?6:brush<=6?10:3;
     drawCanvasTools();
   } else {
     for(int i=0;i<7;++i) if(hit(x,y,26+i*57,424,44,44)){
       pens[selectedPen].finish();
       if (writingOwner == &pens[selectedPen]) keepHandwriting();
       pens[selectedPen].ink=palette[i];
       sendPenColors();
       drawCanvasTools();
       break;
     }
   }
 }
 }held=down;}
void updateJarvisStrip() {
  static uint32_t shown = 0;
  const int peak = max(2, (stripBrightness * JARVIS_STRIP_MAX + 50) / 100);
  const int intensity = 1 + (level * (peak - 1) + 127) / 255;
  const int tintMax = max(stripRed, max(stripGreen, stripBlue));
  const uint32_t color = tintMax ? jarvisStrip.Color(
      (stripRed * intensity + tintMax / 2) / tintMax,
      (stripGreen * intensity + tintMax / 2) / tintMax,
      (stripBlue * intensity + tintMax / 2) / tintMax) : jarvisStrip.Color(0,0,intensity);
  if (color == shown) return;
  jarvisStrip.fill(color);
  jarvisStrip.show();
  shown = color;
}
void outputs(){int hz=0,light=0;unsigned long now=millis();if(now-lastHost>1500){pitch=0;bright=0;level=0;finishAirStrokes();}
 if(mode==LIVE){hz=pitch;light=bright;}else if(mode==SONGS&&song>=0&&!paused){while(song>=0&&now-noteAt>=(unsigned long)songs[song].notes[idx].ms){noteAt+=songs[song].notes[idx].ms;if(++idx>=songs[song].count){stopSong();drawPlayer();break;}}if(song>=0){const Note &n=songs[song].notes[idx];if(now-noteAt<(unsigned long)n.ms*85/100){hz=n.hz;light=180;}}}
 else if(mode==JARVIS&&awake){light=reactive?max(20,level):200;if(booting){unsigned long t=now-bootAt;if(t<1800){light=t*255/1800;if(t<150)hz=330;else if(t>=200&&t<350)hz=440;else if(t>=400&&t<650)hz=660;}else booting=false;}}
 if(muted)hz=0;if(!ledEnabled)light=0;if(hz!=lastHz){if(hz)tone(PIEZO,hz);else noTone(PIEZO);lastHz=hz;}if(light!=lastLED){analogWrite(LED,light);lastLED=light;}
 updateJarvisStrip();
}
void refresh(){if(mode==LIVE){d.fillRect(48,155,196,65,WHITE);d.fillRect(298,155,196,65,WHITE);d.fillRect(548,155,196,65,WHITE);textAt(48,165,String(pitch)+" Hz",4,BLUE);textAt(298,165,noteName(pitch),5,INK);textAt(548,165,String(ledEnabled?bright*100/255:0)+"%",4,BLUE);d.fillRect(48,315,704,115,BG);int prev=372;for(int i=0;i<700;i+=4){int y=372+(pitch&&!muted?35*sin(i*0.00012*pitch+millis()*0.004):0);if(i)d.drawLine(48+i-4,prev,48+i,y,BLUE);prev=y;}}
 else if(mode==SONGS&&song>=0){unsigned long total=0,elapsed=0;for(int i=0;i<songs[song].count;i++){total+=songs[song].notes[i].ms;if(i<idx)elapsed+=songs[song].notes[i].ms;}elapsed+=min((paused?pauseAt:millis())-noteAt,(unsigned long)songs[song].notes[idx].ms);int w=total?min(700UL,elapsed*700/total):0;d.fillRect(48,420,700,8,TRACK);d.fillRect(48,420,w,8,BLUE);}}
void setup(){pinMode(LED,OUTPUT);pinMode(PIEZO,OUTPUT);analogWriteResolution(8);Serial.begin(9600);d.begin();savedCanvas=(uint16_t*)ea_malloc(CANVAS_W*CANVAS_H*sizeof(uint16_t));if(savedCanvas)memset(savedCanvas,0xFF,CANVAS_W*CANVAS_H*sizeof(uint16_t));d.setRotation(1);d.setTextWrap(false);ready=touch.begin();jarvisStrip.begin();jarvisStrip.clear();jarvisStrip.show();screen();}
void loop(){serialInput();serviceGigaMic();handleTouch();outputs();if(mode==CANVAS)sendHandwritingRequest(false);if(millis()-lastFrame>=(mode==JARVIS?33:150)){
  lastFrame=millis();
  if(mode==JARVIS){refreshJarvisVoice();}
  else refresh();
}}
