// Port 607 (kanelynch-nx, de2a0c1): sdk/src/filesystem/opus_resample.h's ResampleFrames (the .opcm decoder's)
// against the loop it replaced, on random filters, buffers, offsets and 1-8 channels: every sample the same.
//   clang++ -std=c++20 -O2 -I sdk/src/filesystem tools/tests/opcm_resample_test.cpp -o ort.exe && ./ort.exe

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>
#include <vector>
#include "opus_resample.h"
using rex::filesystem::opus_resample::kHalf;
using rex::filesystem::opus_resample::kTaps;
using rex::filesystem::opus_resample::ResampleFrames;
struct Filter{uint32_t L=1,M=1;std::vector<float> h;};
static int16_t to16(float v){const float s=v*32768.0f;return int16_t(std::lrint(std::clamp(s,-32768.0f,32767.0f)));}
// the old loop, copied
static void Old(const Filter&filt,const std::vector<float>&buf,int ch,int64_t have,int64_t pre,int64_t d0,uint64_t f0,uint64_t f1,int16_t*out){
  auto at=[&](int64_t m,int c)->float{const int64_t k=m+pre-d0;return (k>=0&&k<have)?buf[size_t(k)*ch+c]:0.0f;};
  float acc[8];
  for(uint64_t f=f0;f<f1;++f){const uint64_t q=f*filt.M;const int64_t i=int64_t(q/filt.L);const float*h=filt.h.data()+size_t(q%filt.L)*kTaps;
    const int64_t j0=i-kHalf+1;const int64_t k0=j0+pre-d0;std::fill(acc,acc+8,0.0f);
    if(k0>=0&&k0+kTaps<=have){const float*x=buf.data()+size_t(k0)*ch;
      if(ch==2){for(int t=0;t<kTaps;++t){acc[0]+=h[t]*x[2*t];acc[1]+=h[t]*x[2*t+1];}}
      else if(ch==1){for(int t=0;t<kTaps;++t)acc[0]+=h[t]*x[t];}
      else{for(int t=0;t<kTaps;++t)for(int c=0;c<ch;++c)acc[c]+=h[t]*x[size_t(t)*ch+c];}}
    else{for(int t=0;t<kTaps;++t)for(int c=0;c<ch;++c)acc[c]+=h[t]*at(j0+t,c);}
    for(int c=0;c<ch;++c)*out++=to16(acc[c]);}}
int main(){std::mt19937 r(1);std::uniform_real_distribution<float>u(-0.6f,0.6f);long bad=0,n=0;
 struct LM{uint32_t L,M;}lms[]={{2,3},{1,3},{1,2},{147,320},{3,4}};
 for(auto lm:lms)for(int ch:{1,2,4,6,8})for(int rep=0;rep<20;rep++){
  Filter fl;fl.L=lm.L;fl.M=lm.M;fl.h.resize(size_t(fl.L)*kTaps);for(auto&v:fl.h)v=u(r)*0.1f;
  int64_t have=200+r()%3000;std::vector<float>buf(size_t(have)*ch);for(auto&v:buf)v=u(r);
  int64_t pre=r()%400,d0=r()%300;uint64_t f0=r()%500,f1=f0+1+r()%2000;
  std::vector<int16_t>a((f1-f0)*ch),b((f1-f0)*ch);
  Old(fl,buf,ch,have,pre,d0,f0,f1,a.data());
  auto at=[&](int64_t m,int c)->float{const int64_t k=m+pre-d0;return (k>=0&&k<have)?buf[size_t(k)*ch+c]:0.0f;};
  auto edge=[&](uint64_t f,int16_t*o){float acc[8]={};const uint64_t q=f*fl.M;const float*h=fl.h.data()+size_t(q%fl.L)*kTaps;const int64_t j0=int64_t(q/fl.L)-kHalf+1;
    for(int t=0;t<kTaps;++t)for(int c=0;c<ch;++c)acc[c]+=h[t]*at(j0+t,c);for(int c=0;c<ch;++c)o[c]=to16(acc[c]);};
  int64_t base=pre-d0;
  switch(ch){case 1:ResampleFrames<1>(fl,buf.data(),have,base,f0,f1,b.data(),edge);break;case 2:ResampleFrames<2>(fl,buf.data(),have,base,f0,f1,b.data(),edge);break;
   case 4:ResampleFrames<4>(fl,buf.data(),have,base,f0,f1,b.data(),edge);break;case 6:ResampleFrames<6>(fl,buf.data(),have,base,f0,f1,b.data(),edge);break;default:ResampleFrames<8>(fl,buf.data(),have,base,f0,f1,b.data(),edge);}
  for(size_t i=0;i<a.size();i++){n++;if(a[i]!=b[i])bad++;}}
 std::printf("samples %ld, different %ld\n",n,bad);return bad!=0;}
