#pragma once

constexpr int CANVAS_X = 20, CANVAS_Y = 80, CANVAS_W = 760, CANVAS_H = 315;
constexpr int MAX_STROKE_POINTS = 192;
constexpr uint16_t CANVAS_CHROME=0x0846, CANVAS_PANEL=0x112A, CANVAS_EDGE=0x2A55, CANVAS_MUTED=0x9DF3;
constexpr int CANVAS_MODE_X=397, CANVAS_REFINE_X=521, CANVAS_CLEAR_X=671;
struct StrokePoint { int x, y; };

uint16_t* savedCanvas = nullptr;
bool canvasDirty = false, smartShapes = true;
bool handwritingMode = false, writingGroup = false, writingSent = false;
int writingLeft, writingTop, writingRight, writingBottom;
unsigned long writingAt = 0;
const char* handwritingStatus = "";
constexpr int CANVAS_PEN_X = 310;

struct CanvasWave {
  bool tracking = false;
  int lowX = 0, highX = 0, direction = 0, sweeps = 0;
  unsigned long lastPalm = 0, lastSweep = 0;

  void reset() { tracking = false; }

  // Count wide horizontal sweeps with alternating directions. A continuous
  // wave fires once. Brief gaps in the open-palm classification are tolerated.
  bool observe(int x, unsigned long now) {
    if (!tracking || now - lastPalm > 250) {
      tracking = true;
      lowX = highX = x;
      direction = sweeps = 0;
    }
    lastPalm = now;
    if (sweeps == 3) return false;
    lowX = min(lowX, x);
    highX = max(highX, x);
    constexpr int minSweep = CANVAS_W / 9;
    if (direction != 1 && x - lowX >= minSweep) direction = 1;
    else if (direction != -1 && highX - x >= minSweep) direction = -1;
    else return false;

    lowX = highX = x;
    if (now - lastSweep > 650) sweeps = 0;
    lastSweep = now;
    return ++sweeps == 3;
  }
};

struct AirStroke {
  explicit AirStroke(uint16_t color) : ink(color) {}
  uint16_t ink;
  bool down = false, keepInk = false, strokeOverflow = false;
  StrokePoint last{}, strokePoints[MAX_STROKE_POINTS];
  int strokeCount = 0, strokeLeft = 0, strokeRight = 0, strokeTop = 0, strokeBottom = 0;
  CanvasWave wave;

  void trackStroke(int x, int y);
  void includeStrokeBounds(int x, int y, int radius);
  bool snapTriangle(int width, int height, float length);
  void snapStroke();
  void draw(int x, int y);
  void finish();
};
AirStroke pens[] = {AirStroke(BLUE), AirStroke(0xF82C)};
int selectedPen = 0;
AirStroke* writingOwner = nullptr;

bool pensDown() { return pens[0].down || pens[1].down; }

void finishAirStrokes() {
  for (auto& pen : pens) pen.finish();
}

void sendPenColors() {
  Serial.print("C,PENS,");
  Serial.print(pens[0].ink);
  Serial.print(',');
  Serial.println(pens[1].ink);
}

void showHandwritingStatus(const char* status) {
  if (!strcmp(handwritingStatus,status)) return;
  handwritingStatus=status;
  d.fillRect(442,424,206,46,CANVAS_PANEL);
  if (*status) {
    // Keep a two-line status clear of the brush control.
    const char* split=status;
    while (*split && split-status<31) ++split;
    if (*split) while (split>status && *split!=' ') --split;
    if (split==status) split=status+min(31,int(strlen(status)));
    char first[32];
    memcpy(first,status,split-status);
    first[split-status]=0;
    textAt(451,433,first,1,WHITE);
    while (*split==' ') ++split;
    if (*split) textAt(451,448,split,1,CANVAS_MUTED);
  }
}

void copyCanvasRegion(int left, int top, int right, int bottom, bool restore) {
  if (!savedCanvas) return;
  for (int y=top; y<=bottom; ++y) {
    for (int x=left; x<=right; ++x) {
      uint16_t& pixel = savedCanvas[(y-CANVAS_Y)*CANVAS_W+x-CANVAS_X];
      if (restore) d.drawPixel(x,y,pixel);
      else pixel = d.getPixel(x,y);
    }
  }
  if (restore) d.endWrite();
}

void saveCanvasIfDirty() {
  if (!canvasDirty) return;
  copyCanvasRegion(CANVAS_X,CANVAS_Y,CANVAS_X+CANVAS_W-1,CANVAS_Y+CANVAS_H-1,false);
  canvasDirty=false;
}

void drawCanvasTools() {
  button(CANVAS_PEN_X,18,80,42,selectedPen==0?"Pen 1":"Pen 2",CANVAS_PANEL);
  button(CANVAS_MODE_X,18,110,42,handwritingMode?"Write":smartShapes?"Shape":"Ink",CANVAS_PANEL);
  button(CANVAS_REFINE_X,18,139,42,"AI refine",0x14D7);
  button(CANVAS_CLEAR_X,18,108,42,"Clear",CANVAS_PANEL);
  for (int i=0;i<7;++i) {
    const int cx=48+i*57;
    d.fillCircle(cx,446,20,CANVAS_PANEL);
    d.fillCircle(cx,446,13,palette[i]);
    d.drawCircle(cx,446,18,pens[selectedPen].ink==palette[i]?CYAN:CANVAS_EDGE);
  }
  button(656,426,118,40,brush<=3?"Brush S":brush<=6?"Brush M":"Brush L",CANVAS_PANEL);
}

void drawAirCanvas() {
  d.startBuffering();
  d.fillScreen(CANVAS_CHROME);
  button(20,18,90,42,"Home",CANVAS_PANEL);
  textAt(130,24,"Air Canvas",3,WHITE);
  d.drawFastHLine(20,69,760,CANVAS_EDGE);
  d.drawFastHLine(20,69,104,CYAN);
  d.drawRoundRect(15,75,770,325,5,CANVAS_EDGE);
  d.drawRect(19,79,762,317,0x547A);
  if (savedCanvas) copyCanvasRegion(20,80,779,394,true);
  else d.fillRect(20,80,760,315,WHITE);
  d.fillRoundRect(20,414,760,61,10,CANVAS_PANEL);
  d.drawRoundRect(20,414,760,61,10,CANVAS_EDGE);
  d.drawFastVLine(432,425,44,CANVAS_EDGE);
  d.drawFastVLine(647,425,44,CANVAS_EDGE);
  drawCanvasTools();
  handwritingStatus="";
  showHandwritingStatus(handwritingMode?"Write, then pause to convert":"Pinch to draw. Wave to clear.");
  d.endBuffering();
}

void keepHandwriting() {
  if (!writingGroup) return;
  copyCanvasRegion(writingLeft,writingTop,writingRight,writingBottom,false);
  writingGroup=false;
}

void AirStroke::includeStrokeBounds(int x, int y, int radius) {
  strokeLeft=max(CANVAS_X,min(strokeLeft,x-radius));
  strokeRight=min(CANVAS_X+CANVAS_W-1,max(strokeRight,x+radius));
  strokeTop=max(CANVAS_Y,min(strokeTop,y-radius));
  strokeBottom=min(CANVAS_Y+CANVAS_H-1,max(strokeBottom,y+radius));
}

void AirStroke::trackStroke(int x, int y) {
  if (!down) {
    keepInk = false;
    if (writingGroup && (writingOwner!=this || x<writingLeft-45 || x>writingRight+45 ||
                        y<writingTop-42 || y>writingBottom+42)) keepHandwriting();
    saveCanvasIfDirty();
    strokeCount=0;
    strokeOverflow=false;
    strokeLeft=strokeRight=x;
    strokeTop=strokeBottom=y;
  }
  includeStrokeBounds(x,y,brush);
  if (strokeCount<MAX_STROKE_POINTS) strokePoints[strokeCount++]={x,y};
  else strokeOverflow=true;
}

void drawInkLine(StrokePoint a, StrokePoint b, int radius, uint16_t color) {
  const int span=max(abs(b.x-a.x),abs(b.y-a.y));
  for (int i=0; i<span; i+=max(1,radius/2)) {
    d.fillCircle(a.x+(b.x-a.x)*i/span,a.y+(b.y-a.y)*i/span,radius,color);
  }
  d.fillCircle(b.x,b.y,radius,color);
}

int cross(StrokePoint a, StrokePoint b, StrokePoint c) {
  return (b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
}

float distanceToEdge(StrokePoint p, StrokePoint a, StrokePoint b) {
  const int dx=b.x-a.x, dy=b.y-a.y;
  const float position=constrain(float((p.x-a.x)*dx+(p.y-a.y)*dy)/(dx*dx+dy*dy),0.0f,1.0f);
  return hypotf(p.x-a.x-position*dx,p.y-a.y-position*dy);
}

bool AirStroke::snapTriangle(int width,int height,float length) {
  const int step=max(1,strokeCount/22);
  StrokePoint a{},b{},c{};
  int area=0;
  for (int i=0;i<strokeCount;i+=step)
    for (int j=i+step;j<strokeCount;j+=step)
      for (int k=j+step;k<strokeCount;k+=step) {
        const int size=abs(cross(strokePoints[i],strokePoints[j],strokePoints[k]));
        if (size>area) {area=size;a=strokePoints[i];b=strokePoints[j];c=strokePoints[k];}
      }
  if (area<width*height*.45f) return false;
  const float perimeter=hypotf(a.x-b.x,a.y-b.y)+hypotf(b.x-c.x,b.y-c.y)+hypotf(c.x-a.x,c.y-a.y);
  if (length<perimeter*.91f || length>perimeter*1.23f) return false;
  const float tolerance=max(3.0f,min(8.0f,min(width,height)*.085f));
  for (int i=0;i<strokeCount;++i) {
    const StrokePoint p=strokePoints[i];
    if (min(distanceToEdge(p,a,b),min(distanceToEdge(p,b,c),distanceToEdge(p,c,a)))>tolerance) return false;
  }
  copyCanvasRegion(strokeLeft,strokeTop,strokeRight,strokeBottom,true);
  drawInkLine(a,b,brush,ink);
  drawInkLine(b,c,brush,ink);
  drawInkLine(c,a,brush,ink);
  return true;
}

void AirStroke::snapStroke() {
  if (!smartShapes || strokeOverflow || strokeCount<3) return;
  const StrokePoint first=strokePoints[0], last=strokePoints[strokeCount-1];
  const int dx=last.x-first.x, dy=last.y-first.y;
  const float chord=hypotf(dx,dy);
  float length=0;
  for (int i=1; i<strokeCount; ++i) {
    length+=hypotf(strokePoints[i].x-strokePoints[i-1].x,strokePoints[i].y-strokePoints[i-1].y);
  }
  if (chord>=20 && length<=chord*1.22f) {
    const float tolerance=max(3.0f,min(11.0f,chord*.12f));
    for (int i=1; i<strokeCount-1; ++i) {
      const int x=strokePoints[i].x-first.x, y=strokePoints[i].y-first.y;
      if (abs(x*dy-y*dx)>chord*tolerance) return;
    }
    copyCanvasRegion(strokeLeft,strokeTop,strokeRight,strokeBottom,true);
    drawInkLine(first,last,brush,ink);
    return;
  }

  const int width=strokeRight-strokeLeft-2*brush, height=strokeBottom-strokeTop-2*brush;
  if (strokeCount<8 || min(width,height)<20 || chord>min(width,height)*.36f) return;
  const int x=(strokeLeft+strokeRight)/2, y=(strokeTop+strokeBottom)/2;
  const int rx=width/2, ry=height/2;
  int corners=0;
  bool nearEdges=true;
  for (int i=0; i<strokeCount; ++i) {
    const float nx=(strokePoints[i].x-x)/float(rx), ny=(strokePoints[i].y-y)/float(ry);
    if (max(fabsf(nx),fabsf(ny))<.78f) nearEdges=false;
    if (fabsf(nx)>.72f && fabsf(ny)>.72f) corners |= 1 << ((nx>0)*2 + (ny>0));
  }
  if (nearEdges && corners==15 && length>.84f*2*(width+height) && length<1.2f*2*(width+height)) {
    copyCanvasRegion(strokeLeft,strokeTop,strokeRight,strokeBottom,true);
    for (int offset=1-brush; offset<brush; ++offset)
      d.drawRect(x-rx-offset,y-ry-offset,2*(rx+offset)+1,2*(ry+offset)+1,ink);
    return;
  }
  if (snapTriangle(width,height,length)) return;
  if (max(rx,ry)>min(rx,ry)*3 || length<2.55f*(rx+ry) || length>3.85f*(rx+ry)) return;
  for (int i=0; i<strokeCount; ++i) {
    const float distance=hypotf((strokePoints[i].x-x)/float(rx),(strokePoints[i].y-y)/float(ry));
    if (fabsf(distance-1)>.24f) return;
  }
  copyCanvasRegion(strokeLeft,strokeTop,strokeRight,strokeBottom,true);
  const bool circle=abs(rx-ry)<=min(rx,ry)*.15f;
  for (int offset=max(1-brush,1-min(rx,ry)); offset<brush; ++offset) {
    if (circle) d.drawCircle(x,y,(rx+ry)/2+offset,ink);
    else d.drawEllipse(x,y,rx+offset,ry+offset,ink);
  }
  if (circle) includeStrokeBounds(x,y,(rx+ry)/2+brush);
}

void AirStroke::finish() {
  if (!down) return;
  if (savedCanvas && handwritingMode && !keepInk) {
    writingOwner=this;
    writingLeft=writingGroup?min(writingLeft,strokeLeft):strokeLeft;
    writingTop=writingGroup?min(writingTop,strokeTop):strokeTop;
    writingRight=writingGroup?max(writingRight,strokeRight):strokeRight;
    writingBottom=writingGroup?max(writingBottom,strokeBottom):strokeBottom;
    writingGroup=true;
    writingSent=false;
    writingAt=millis();
    showHandwritingStatus("Pause to convert handwriting");
  } else if (savedCanvas) {
    d.startBuffering();
    if (!keepInk && !handwritingMode) snapStroke();
    copyCanvasRegion(strokeLeft,strokeTop,strokeRight,strokeBottom,false);
    d.endBuffering();
  }
  down=false;
  ++canvasRevision;
}

void sendHandwritingRequest(bool manual) {
  if (!writingGroup || writingSent || pensDown() || (!manual && millis()-writingAt<1450)) return;
  writingSent=true;
  const int width=writingRight-writingLeft+1, height=writingBottom-writingTop+1;
  if (width<3 || height<12 || width>520 || height>165) {
    showHandwritingStatus("Write one line of letters or numbers, then pause");
    return;
  }
  for (int y=writingTop; y<=writingBottom; ++y)
    for (int x=writingLeft; x<=writingRight; ++x)
      if (savedCanvas[(y-CANVAS_Y)*CANVAS_W+x-CANVAS_X]!=WHITE) {
        showHandwritingStatus("Use an empty area to convert handwriting");
        return;
      }
  char event[80];
  snprintf(event,sizeof(event),"C,WRITE,%lu,%d,%d,%d,%d",canvasRevision,
           writingLeft-CANVAS_X,writingTop-CANVAS_Y,writingRight-CANVAS_X,writingBottom-CANVAS_Y);
  Serial.println(event);
  showHandwritingStatus("Reading handwriting...");
}

void applyHandwriting(unsigned long revision, const char* text) {
  if (!handwritingMode || !writingGroup || !writingSent || pensDown() || revision!=canvasRevision) return;
  const int count=strlen(text);
  if (!count) {
    showHandwritingStatus("Kept your ink. Try clearer letters");
    return;
  }
  if (count<1 || count>28) return;
  for (int i=0; i<count; ++i) {
    const char c=text[i];
    if (!((c>='0'&&c<='9')||(c>='A'&&c<='Z')||(c>='a'&&c<='z')||c==' ')) return;
  }
  const int height=writingBottom-writingTop+1;
  const int preferred=min(10,height/8)*6*count;
  const int extra=max(0,preferred-(writingRight-writingLeft+1));
  const int left=max(CANVAS_X,writingLeft-extra/2);
  const int right=min(CANVAS_X+CANVAS_W-1,writingRight+(extra+1)/2);
  bool canExpand=true;
  for (int y=writingTop; y<=writingBottom && canExpand; ++y)
    for (int x=left; x<=right; ++x)
      if (savedCanvas[(y-CANVAS_Y)*CANVAS_W+x-CANVAS_X]!=WHITE) {canExpand=false;break;}
  if (canExpand) {writingLeft=left;writingRight=right;}
  const int width=writingRight-writingLeft+1;
  const int size=min(10,min(width/(6*count),height/8));
  if (size<1) {
    showHandwritingStatus("Kept your ink. Write a little larger");
    return;
  }
  d.startBuffering();
  copyCanvasRegion(writingLeft,writingTop,writingRight,writingBottom,true);
  textAt(writingLeft+(width-6*count*size)/2,writingTop+(height-8*size)/2,text,size,writingOwner->ink);
  d.endBuffering();
  keepHandwriting();
  ++canvasRevision;
  showHandwritingStatus("Converted to text");
}

// Compare against the original pixels throughout the pass. This prevents one
// correction from spreading into the next pixel and preserves thin strokes.
int cleanAirCanvas() {
  if (pensDown()) return 3;
  if (!savedCanvas) return 4;
  keepHandwriting();
  saveCanvasIfDirty();
  bool anyInk=false, changed=false;
  d.startBuffering();
  for (int y=0; y<CANVAS_H; ++y) {
    for (int x=0; x<CANVAS_W; ++x) {
      const int index=y*CANVAS_W+x;
      const uint16_t pixel=savedCanvas[index];
      if (pixel!=WHITE) anyInk=true;
      if (x==0 || x==CANVAS_W-1 || y==0 || y==CANVAS_H-1) continue;
      const uint16_t neighbors[]={savedCanvas[index-CANVAS_W-1],savedCanvas[index-CANVAS_W],
        savedCanvas[index-CANVAS_W+1],savedCanvas[index-1],savedCanvas[index+1],
        savedCanvas[index+CANVAS_W-1],savedCanvas[index+CANVAS_W],savedCanvas[index+CANVAS_W+1]};
      int inkCount=0, votes=0;
      uint16_t inkColor=WHITE;
      for (uint16_t neighbor : neighbors) {
        if (neighbor==WHITE) continue;
        ++inkCount;
        if (votes==0) {inkColor=neighbor;votes=1;}
        else votes+=neighbor==inkColor?1:-1;
      }
      uint16_t cleaned=pixel;
      if (pixel==WHITE && inkCount>=6) {
        int sameColor=0;
        for (uint16_t neighbor : neighbors) if (neighbor==inkColor) ++sameColor;
        if (sameColor>=6) cleaned=inkColor;
      } else if (pixel!=WHITE && inkCount==0) {
        cleaned=WHITE;
      }
      if (cleaned!=pixel) {d.drawPixel(x+CANVAS_X,y+CANVAS_Y,cleaned);changed=true;}
    }
  }
  d.endBuffering();
  if (changed) {canvasDirty=true;++canvasRevision;}
  return changed?1:anyInk?2:0;
}
