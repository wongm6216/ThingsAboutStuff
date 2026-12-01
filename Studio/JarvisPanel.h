#pragma once

constexpr uint16_t HUD_VOID=0x0023, HUD_GRID=0x082B, HUD_SURFACE=0x0867;
constexpr uint16_t HUD_EDGE=0x1993, HUD_INDIGO=0x41D0, HUD_MUTED=0x8CB6;
constexpr int CORE_X=400, CORE_Y=223;
struct JarvisControl { int x,y,w,h; };
constexpr JarvisControl HUD_HOME{20,18,90,42};
constexpr JarvisControl HUD_LISTEN{281,413,238,45};
constexpr JarvisControl HUD_PIEZO{619,274,142,42};
constexpr JarvisControl HUD_LED{619,327,142,42};

unsigned long voiceAt=0;
bool voiceSeen=false;
int voiceState=0, voiceVolume=0;
int shownVoice=-1, shownEnergy=-1, shownMic=-1, shownPlayback=-1, shownTint=-1, shownGain=-1;

bool jarvisHit(int x,int y,const JarvisControl& control) {
  return hit(x,y,control.x,control.y,control.w,control.h);
}

void hudButton(const JarvisControl& control,const char* label,uint16_t border,bool primary=false) {
  d.fillRoundRect(control.x,control.y,control.w,control.h,9,primary?0x1CF7:HUD_SURFACE);
  d.drawRoundRect(control.x,control.y,control.w,control.h,9,border);
  const int textX=control.x+(control.w-12*strlen(label))/2;
  textAt(textX,control.y+(control.h-16)/2,label,2,WHITE);
}

void hudCard(int x,int y,int w,int h) {
  d.fillRoundRect(x,y,w,h,12,HUD_SURFACE);
  d.drawRoundRect(x,y,w,h,12,HUD_EDGE);
  d.drawFastHLine(x+16,y,30,CYAN);
  d.drawFastHLine(x+w-46,y+h-1,30,HUD_INDIGO);
}

void drawJarvisPanel() {
  d.startBuffering();
  d.fillScreen(HUD_VOID);
  for (int x=16;x<800;x+=24) for (int y=83;y<406;y+=24) {
    const bool star=((x*13+y*7)%19)==0;
    d.drawPixel(x,y,star?HUD_MUTED:HUD_GRID);
  }
  for (int x=218;x<=582;x+=28) d.drawFastVLine(x,88,306,HUD_GRID);
  for (int y=97;y<=392;y+=28) d.drawFastHLine(217,y,367,HUD_GRID);
  hudButton(HUD_HOME,"Home",HUD_EDGE);
  textAt(132,19,"JARVIS",4,WHITE);
  textAt(135,55,"VOICE CONSOLE",1,CYAN);
  d.drawFastHLine(20,74,760,HUD_EDGE);
  d.drawFastHLine(20,74,150,CYAN);

  hudCard(20,103,176,258);
  textAt(36,123,"Audio signals",2,WHITE);
  textAt(36,167,"MICROPHONE",1,HUD_MUTED);
  textAt(36,228,"JARVIS VOICE",1,HUD_MUTED);
  d.drawFastHLine(36,280,144,HUD_EDGE);
  textAt(36,297,"Say Jarvis",2,CYAN);
  textAt(36,327,"or tap Listen",1,HUD_MUTED);

  hudCard(604,103,176,139);
  textAt(620,123,"LED strip",2,WHITE);
  textAt(620,154,"REACTS TO SOUND",1,HUD_MUTED);
  textAt(620,195,"Tint",2,WHITE);
  hudButton(HUD_PIEZO,muted?"Piezo off":"Piezo on",HUD_EDGE);
  hudButton(HUD_LED,ledEnabled?"D3 LED on":"D3 LED off",HUD_EDGE);

  d.drawFastHLine(20,400,760,HUD_EDGE);
  hudButton(HUD_LISTEN,"Listen",CYAN,true);
  shownVoice=shownEnergy=shownMic=shownPlayback=shownTint=shownGain=-1;
  d.endBuffering();
}

void hudMeter(int y,int value,uint16_t accent) {
  constexpr int segments=12;
  for (int i=0;i<segments;++i) {
    const bool on=i<value;
    d.fillRoundRect(36+i*12,y,9,17,2,on?accent:HUD_GRID);
  }
}

void drawJarvisCore(uint16_t accent,int energy) {
  constexpr float TURN=6.2831853f;
  d.fillCircle(CORE_X,CORE_Y,119,HUD_VOID);
  d.drawCircle(CORE_X,CORE_Y,118,HUD_EDGE);
  d.drawCircle(CORE_X,CORE_Y,108,HUD_INDIGO);
  d.drawCircle(CORE_X,CORE_Y,91,HUD_EDGE);
  d.drawCircle(CORE_X,CORE_Y,78,HUD_EDGE);
  d.fillCircle(CORE_X,CORE_Y,69,HUD_SURFACE);
  d.drawCircle(CORE_X,CORE_Y,70,accent);
  for (int i=0;i<64;++i) {
    const float angle=TURN*i/64;
    const float x=cosf(angle),y=sinf(angle);
    const bool hot=min(i,64-i)<=energy || abs(i-32)<=energy;
    const int from=hot?93:99;
    const int to=(i%8)==0?116:104;
    d.drawLine(CORE_X+roundf(x*from),CORE_Y+roundf(y*from),
               CORE_X+roundf(x*to),CORE_Y+roundf(y*to),
               hot?accent:((i/8)%2?HUD_EDGE:HUD_INDIGO));
  }
  for (int i=0;i<6;++i) {
    const float angle=TURN*(i+.5f)/6;
    d.fillCircle(CORE_X+roundf(cosf(angle)*81),CORE_Y+roundf(sinf(angle)*81),2,accent);
  }
  const int rail[]={3,6,9,12,15,12,9,6,3};
  for (int i=0;i<9;++i) {
    const int height=8+(2+energy)*rail[i]/3;
    d.fillRoundRect(CORE_X-47+i*11,CORE_Y-height/2,6,height,3,accent);
  }
}

void refreshJarvisVoice() {
  const int state=voiceSeen && millis()-voiceAt<1000?voiceState:0;
  const int mic=(level*12+254)/255;
  const int playback=state==4?(voiceVolume*12+254)/255:0;
  const int energy=state==4?max(1,playback):state==2?max(1,mic):state==3?5:0;
  const int tint=d.color565(stripRed,stripGreen,stripBlue);
  const uint16_t accent[]={HUD_MUTED,CYAN,0x57FA,0xFD86,0xD43F};
  const char* label[]={"Offline","Ready","Listening","Thinking","Speaking"};
  const char* hint[]={"Start Studio on your Mac","Ready for a request","Say your question or command",
                      "Processing your request","Playing voice on the Mac"};
  if (state==shownVoice && energy==shownEnergy && mic==shownMic &&
      playback==shownPlayback && tint==shownTint && stripBrightness==shownGain) return;

  d.startBuffering();
  if (state!=shownVoice || energy!=shownEnergy) drawJarvisCore(accent[state],energy);
  if (state!=shownVoice) {
    d.fillRect(602,20,178,40,HUD_VOID);
    d.drawRoundRect(612,20,168,40,9,HUD_EDGE);
    d.fillCircle(629,40,4,accent[state]);
    textAt(642,36,state?"MAC CONNECTED":"VOICE OFFLINE",1,WHITE);
    d.fillRect(220,346,360,45,HUD_VOID);
    textAt(CORE_X-9*strlen(label[state]),348,label[state],3,accent[state]);
    textAt(CORE_X-3*strlen(hint[state]),378,hint[state],1,HUD_MUTED);
  }
  if (mic!=shownMic) hudMeter(187,mic,CYAN);
  if (playback!=shownPlayback || state!=shownVoice) hudMeter(248,playback,accent[4]);
  if (tint!=shownTint || stripBrightness!=shownGain) {
    d.fillRect(620,170,144,12,HUD_SURFACE);
    char gainLabel[24];
    snprintf(gainLabel,sizeof(gainLabel),"Peak: %u%%",unsigned(stripBrightness));
    textAt(620,171,gainLabel,1,HUD_MUTED);
    d.fillRect(682,184,80,40,HUD_SURFACE);
    d.fillRoundRect(689,188,65,28,7,tint);
    d.drawRoundRect(689,188,65,28,7,HUD_EDGE);
  }
  d.endBuffering();
  shownVoice=state; shownEnergy=energy; shownMic=mic; shownPlayback=playback;
  shownTint=tint; shownGain=stripBrightness;
}
