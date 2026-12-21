/* Bounded PalmDOC decoder for unencrypted MOBI text records. */
#include <stdint.h>
__declspec(dllexport) int decode_record(const uint8_t *src, int n, uint8_t *dest, int limit) {
    int i=0, out=0;
    while(i<n) {
        unsigned b=src[i++];
        if (out>=limit) return -1;
        if (b>0 && b<=8) {
            if ((int)b>n-i || (int)b>limit-out) return -1;
            while (b--) dest[out++]=src[i++];
        } else if (b<128) {
            dest[out++]=b;
        } else if (b>=192) {
            if(out+2>limit) return -1;
            dest[out++]=' ';
            dest[out++]=b^128;
        } else {
            if(i>=n) return -1;
            unsigned word=(b-128)*256+src[i++];
            int distance=word>>3, length=(word&7)+3;
            if(distance==0 || distance>out || out+length>limit) return -1;
            while(length--) {
                dest[out]=dest[out-distance];
                out++;
            }
        }
    }
    return out;
}
