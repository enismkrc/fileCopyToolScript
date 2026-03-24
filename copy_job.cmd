@echo off
REM EXE ile ayni klasorde dursun.
REM Cift tikla calistirmada bu dosya otomatik okunur.

set SOURCE=D:\enis-project\kopyalama_deneme\generated
set DEST=D:\enis-project\kopyalama_deneme\application
set ON_CONFLICT=overwrite

REM KOPYALANACAKLAR
set COPY=.

REM KOPYALANMAYACAKLAR (istege bagli)
set SKIP=dontCopy.c
set SKIP=dontCopy.h
REM set SKIP=**\test_*.c
REM set SKIP=ornek\istenmeyen.h
