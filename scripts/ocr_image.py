#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图搜文（OCR）：两通道——easyocr（本地免费，默认）/ tesseract。

用法:
  python ocr_image.py 图片路径 [--via easyocr|tesseract] [--detail]
输出: 默认纯文本到 stdout；--detail 时 JSON {via, text, ...}
依赖: easyocr（本地，首跑下载模型慢）；pytesseract（另需系统装 tesseract.exe）
说明: 手写体/公式/复杂排版的视觉转录由 harness（调用方 Agent 的多模态能力）直接看图完成，
      本脚本只负责确定性本地 OCR，不持有任何 LLM key。
"""
import argparse
import json
import sys

from common import setup_stdio


def ocr_easyocr(path, langs, detail=False):
    import easyocr
    reader = easyocr.Reader(langs, verbose=False)
    if detail:
        return reader.readtext(path, detail=1)
    return "\n".join(reader.readtext(path, detail=0))


def ocr_tesseract(path, langs):
    import pytesseract
    # --lang 默认用 easyocr 命名（ch_sim/en），tesseract 要 chi_sim/eng；
    # 不映射时默认参数下这条通道必然报 "Error opening data file ...ch_sim.traineddata"
    _map = {"ch_sim": "chi_sim", "ch_tra": "chi_tra", "en": "eng", "ja": "jpn",
            "ko": "kor", "korean": "kor", "ru": "rus", "fr": "fra", "de": "deu"}
    lang = "+".join(_map.get(x, x) for x in langs)
    return pytesseract.image_to_string(path, lang=lang)


def main():
    setup_stdio()
    ap = argparse.ArgumentParser(description="图搜文（OCR）：easyocr / tesseract 两通道本地识别")
    ap.add_argument("image")
    ap.add_argument("--via", default="easyocr", choices=["easyocr", "tesseract"],
                    help="默认 easyocr（本地免费）；tesseract 需系统装有 tesseract.exe")
    ap.add_argument("--lang", default="ch_sim,en", help="easyocr 语言，逗号分隔")
    ap.add_argument("--detail", action="store_true", help="JSON 输出（含置信度/坐标）")
    args = ap.parse_args()
    langs = [x.strip() for x in args.lang.split(",") if x.strip()]

    try:
        if args.via == "easyocr":
            result = {"via": "easyocr", "text": ocr_easyocr(args.image, langs, args.detail)}
        else:
            result = {"via": "tesseract", "text": ocr_tesseract(args.image, langs)}
    except Exception as e:
        print(json.dumps({"error": f"{type(e).__name__} {str(e)[:150]}",
                          "建议": "easyocr 失败→pip install easyocr；tesseract 失败→装 tesseract.exe 或改用 easyocr"},
                         ensure_ascii=False))
        sys.exit(1)

    if args.detail:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    else:
        print(result["text"])


if __name__ == "__main__":
    main()
