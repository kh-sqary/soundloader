#!/bin/bash
# ffmpeg.exe صوت بس للويندوز — بيتعمل cross-compile على Linux بـ mingw-w64 (static، ملف واحد)
set -euo pipefail
OUT="$1"
H=x86_64-w64-mingw32
W="$(mktemp -d)"; P="$W/prefix"; mkdir -p "$P"
cd "$W"
JOBS=$(nproc)

echo "::group::zlib"
curl -fsSL -o z.tgz "https://github.com/madler/zlib/releases/download/v1.3.1/zlib-1.3.1.tar.gz"
tar xzf z.tgz && cd zlib-1.3.1
make -f win32/Makefile.gcc PREFIX=$H- -j"$JOBS" libz.a >/dev/null
mkdir -p "$P/lib" "$P/include" && cp libz.a "$P/lib/" && cp zlib.h zconf.h "$P/include/"
cd "$W"; echo "::endgroup::"

echo "::group::lame"
curl -fsSL -o lame.tgz "https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz"
tar xzf lame.tgz && cd lame-3.100
sed -i '/lame_init_old/d' include/libmp3lame.sym
./configure --host=$H --prefix="$P" --disable-shared --enable-static --disable-frontend --disable-debug --disable-dependency-tracking >/dev/null
make -j"$JOBS" >/dev/null && make install >/dev/null
cd "$W"; echo "::endgroup::"

echo "::group::opus"
curl -fsSL -o opus.tgz "https://downloads.xiph.org/releases/opus/opus-1.5.2.tar.gz"
tar xzf opus.tgz && cd opus-1.5.2
./configure --host=$H --prefix="$P" --disable-shared --enable-static --disable-doc --disable-extra-programs --disable-dependency-tracking --disable-stack-protector >/dev/null
make -j"$JOBS" >/dev/null && make install >/dev/null
cd "$W"; echo "::endgroup::"

echo "::group::ffmpeg"
curl -fsSL -o ff.tar.xz "https://ffmpeg.org/releases/ffmpeg-7.1.tar.xz"
tar xf ff.tar.xz && cd ffmpeg-7.1
export PKG_CONFIG_PATH="$P/lib/pkgconfig" PKG_CONFIG_LIBDIR="$P/lib/pkgconfig"
./configure \
  --prefix="$P" --pkg-config=pkg-config --pkg-config-flags=--static \
  --arch=x86_64 --target-os=mingw32 --cross-prefix=$H- --enable-cross-compile \
  --extra-cflags="-I$P/include" --extra-ldflags="-L$P/lib -static" --extra-libs="-lz" \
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
  --enable-filter=aresample,aformat,anull,atrim,scale,format,null,crop,hflip,vflip,transpose,trim,copy,abuffer,abuffersink,buffer,buffersink \
  || { tail -40 ffbuild/config.log; exit 1; }
make -j"$JOBS" >/dev/null
$H-strip ffmpeg.exe
mkdir -p "$OUT" && cp ffmpeg.exe "$OUT/ffmpeg.exe"
echo "::endgroup::"
ls -la "$OUT/ffmpeg.exe"
