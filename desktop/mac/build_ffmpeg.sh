#!/bin/bash
# ffmpeg صوت بس (MP3 / AAC / OPUS / FLAC / WAV + أغلفة JPG/PNG/WEBP) — static، من غير مكتبات خارجية
set -euo pipefail
OUT="$1"                       # فين نحط ملف ffmpeg
export MACOSX_DEPLOYMENT_TARGET=11.0
W="$(mktemp -d)"; P="$W/prefix"; mkdir -p "$P"
cd "$W"
JOBS=$(sysctl -n hw.ncpu)

echo "::group::lame"
curl -fsSL -o lame.tgz "https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz"
tar xzf lame.tgz && cd lame-3.100
sed -i '' '/lame_init_old/d' include/libmp3lame.sym
./configure --prefix="$P" --disable-shared --enable-static --disable-frontend --disable-debug --disable-dependency-tracking >/dev/null
make -j"$JOBS" >/dev/null && make install >/dev/null
cd "$W"; echo "::endgroup::"

echo "::group::opus"
curl -fsSL -o opus.tgz "https://downloads.xiph.org/releases/opus/opus-1.5.2.tar.gz"
tar xzf opus.tgz && cd opus-1.5.2
./configure --prefix="$P" --disable-shared --enable-static --disable-doc --disable-extra-programs --disable-dependency-tracking >/dev/null
make -j"$JOBS" >/dev/null && make install >/dev/null
cd "$W"; echo "::endgroup::"

echo "::group::ffmpeg"
curl -fsSL -o ff.tar.xz "https://ffmpeg.org/releases/ffmpeg-7.1.tar.xz"
tar xf ff.tar.xz && cd ffmpeg-7.1
export PKG_CONFIG_PATH="$P/lib/pkgconfig"
./configure \
  --prefix="$P" --pkg-config-flags=--static \
  --extra-cflags="-I$P/include -mmacosx-version-min=11.0" \
  --extra-ldflags="-L$P/lib -mmacosx-version-min=11.0" \
  --disable-everything --disable-autodetect --disable-doc --disable-debug \
  --disable-programs --enable-ffmpeg --disable-network --disable-x86asm \
  --enable-small --enable-zlib --enable-libmp3lame --enable-libopus \
  --enable-avcodec --enable-avformat --enable-avfilter --enable-swresample --enable-swscale \
  --enable-protocol=file,pipe \
  --enable-demuxer=mp3,aac,mov,ogg,flac,wav,mpegts,matroska,image2,image_jpeg_pipe,image_png_pipe,image_webp_pipe,mjpeg \
  --enable-muxer=mp3,ipod,mp4,mov,ogg,opus,flac,wav,adts,image2,mjpeg \
  --enable-decoder=mp3,mp3float,aac,aac_fixed,opus,vorbis,flac,alac,pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,mjpeg,png,webp,bmp \
  --enable-encoder=libmp3lame,aac,libopus,flac,alac,pcm_s16le,pcm_s24le,mjpeg,png \
  --enable-parser=aac,aac_latm,mpegaudio,opus,flac,vorbis,mjpeg,png,webp \
  --enable-bsf=aac_adtstoasc,extract_extradata,mjpeg2jpeg \
  --enable-filter=aresample,aformat,anull,atrim,scale,format,null,crop,hflip,vflip,transpose,trim,copy,abuffer,abuffersink,buffer,buffersink
make -j"$JOBS" >/dev/null
strip ffmpeg
mkdir -p "$OUT" && cp ffmpeg "$OUT/ffmpeg"
echo "::endgroup::"
ls -la "$OUT/ffmpeg"
"$OUT/ffmpeg" -hide_banner -version | head -1
