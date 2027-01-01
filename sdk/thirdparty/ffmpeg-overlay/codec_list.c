static const AVCodec* const codec_list[] = {
#if CONFIG_MP3FLOAT_DECODER
    &ff_mp3float_decoder,
#endif
/* Port 1495 (host code round, 2026-12-27): the fixed-point MP3 decoder only where there is no mp3float: avcodec_find_decoder
   gives the first of an id, and nobody asks for a decoder by its name, so it was never opened (25 KB). */
#if CONFIG_MP3_DECODER && !CONFIG_MP3FLOAT_DECODER
    &ff_mp3_decoder,
#endif
#if CONFIG_WMAPRO_DECODER
    &ff_wmapro_decoder,
#endif
#if CONFIG_WMAV2_DECODER
    &ff_wmav2_decoder,
#endif
#if CONFIG_XMAFRAMES_DECODER
    &ff_xmaframes_decoder,
#endif
#if CONFIG_WMV3_DECODER && !defined(RENUT_WITHOUT_WMV3)  /* port 1929: CMake RENUT_WMV3_DECODER (app/CMakeLists.txt) */
    &ff_wmv3_decoder,
#endif
    NULL};
