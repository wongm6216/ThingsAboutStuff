#pragma once

#include <atomic>
#include <PDM.h>

constexpr int MIC_RATE=16000, MIC_SAMPLES=512, MIC_SLOTS=10;
int16_t micBlocks[MIC_SLOTS][MIC_SAMPLES];
int16_t micDiscard[MIC_SAMPLES];
std::atomic<unsigned> micRead{0}, micWrite{0};
bool micRunning=false, micTesting=false;
unsigned long micLeaseAt=0;
unsigned micTestBlocks=0;
int micTestLow=32767, micTestHigh=-32768;

void receiveMicBlock() {
  const unsigned cursor=micWrite.load(std::memory_order_relaxed);
  const unsigned next=(cursor+1)%MIC_SLOTS;
  const bool full=next==micRead.load(std::memory_order_acquire);
  const int bytes=PDM.read(full?micDiscard:micBlocks[cursor],sizeof(micDiscard));
  if (!full && bytes==sizeof(micDiscard)) micWrite.store(next,std::memory_order_release);
}

bool startGigaMic() {
  if (micRunning) return true;
  micRead.store(0,std::memory_order_relaxed);
  micWrite.store(0,std::memory_order_relaxed);
  // Set the full DMA buffer size before begin() takes its buffer pointer.
  PDM.setBufferSize(sizeof(micDiscard));
  PDM.onReceive(receiveMicBlock);
  micRunning=PDM.begin(1,MIC_RATE);
  micLeaseAt=millis();
  return micRunning;
}

void stopGigaMic() {
  if (micRunning) PDM.end();
  micRunning=false;
  micTesting=false;
}

void handleGigaMic(const char* packet) {
  if (!strcmp(packet,"P,START")) {
    if (micTesting) stopGigaMic();
    const bool started=startGigaMic();
    micLeaseAt=millis();
    Serial.println(started?"P,READY":"P,ERROR");
  } else if (!strcmp(packet,"P,PING")) {
    micLeaseAt=millis();
  } else if (!strcmp(packet,"P,STOP")) {
    stopGigaMic();
  } else if (!strcmp(packet,"P,TEST") && !micRunning) {
    micTestBlocks=0;
    micTestLow=32767;
    micTestHigh=-32768;
    micTesting=startGigaMic();
    if (!micTesting) Serial.println("P,ERROR");
  }
}

void serviceGigaMic() {
  if (!micRunning) return;
  if (micTesting && millis()-micLeaseAt>=1000) {
    stopGigaMic();
    Serial.print("P,TEST,");
    Serial.print(micTestBlocks);
    Serial.print(',');
    Serial.println(micTestBlocks?micTestHigh-micTestLow:0);
    return;
  }
  if (!micTesting && millis()-micLeaseAt>=4000) {stopGigaMic();return;}
  if (!Serial) return;
  for (int batch=0;batch<2;++batch) {
    const unsigned slot=micRead.load(std::memory_order_relaxed);
    if (slot==micWrite.load(std::memory_order_acquire)) break;
    if (micTesting) {
      ++micTestBlocks;
      for (int16_t sample : micBlocks[slot]) {
        micTestLow=min(micTestLow,int(sample));
        micTestHigh=max(micTestHigh,int(sample));
      }
    } else {
      constexpr char header[]="P,AUDIO\n";
      uint8_t packet[sizeof(header)-1+sizeof(micDiscard)];
      memcpy(packet,header,sizeof(header)-1);
      memcpy(packet+sizeof(header)-1,micBlocks[slot],sizeof(micDiscard));
      Serial.write(packet,sizeof(packet));
    }
    micRead.store((slot+1)%MIC_SLOTS,std::memory_order_release);
  }
}
