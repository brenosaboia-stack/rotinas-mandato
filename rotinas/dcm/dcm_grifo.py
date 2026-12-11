#!/usr/bin/env python3
"""Grifa em amarelo o nome PEDRO DUARTE nas páginas do DCM (também quando quebra de linha ou hifenização separa o nome).
Uso:
  python3 -I dcm_grifo.py png PDF PAGINA SAIDA.png    -> página inteira em PNG, com o nome grifado
  python3 -I dcm_grifo.py pdf PDF_ENTRADA SAIDA.pdf   -> mesmo PDF (páginas originais) com grifos como anotação de destaque
Imprime: GRIFO_OK <arquivo> grifos=<n> ou GRIFO_FALHA <motivo>."""
import os, re, subprocess, sys, unicodedata


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").upper()
    return re.sub(r"[^A-Z\-]", "", s)


def palavras(pdf, p):
    h = subprocess.run(["pdftotext", "-f", str(p), "-l", str(p), "-bbox", pdf, "-"], capture_output=True, text=True).stdout
    return [(float(a), float(b), float(c), float(d), t) for a, b, c, d, t in
            re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', h)]


def caixas(pdf, p):
    """Caixas (x0, y0, x1, y1, origem no topo) das palavras que formam PEDRO DUARTE."""
    W = palavras(pdf, p)
    out = []
    for i, w in enumerate(W):
        if norm(w[4]) != "PEDRO":
            continue
        n1 = norm(W[i + 1][4]) if i + 1 < len(W) else ""
        n2 = norm(W[i + 2][4]) if i + 2 < len(W) else ""
        if n1.startswith("DUARTE"):
            out += [w, W[i + 1]]
        elif n1.endswith("-") and (n1[:-1] + n2).startswith("DUARTE"):  # DUAR- TE
            out += [w, W[i + 1], W[i + 2]]
    return out + caixas_ocr(pdf, p, out)


def caixas_ocr(pdf, p, ja):
    """Nome escrito dentro de imagens (quadros e tabelas coladas como figura): OCR com tesseract, se houver."""
    import difflib, shutil, tempfile
    if not shutil.which("tesseract"):
        return []
    tmp = tempfile.mkdtemp()
    subprocess.run(["pdftoppm", "-f", str(p), "-l", str(p), "-r", "300", "-png", "-singlefile", pdf, tmp + "/pg"], check=True)
    subprocess.run(["tesseract", tmp + "/pg.png", tmp + "/o", "tsv"], capture_output=True)
    try:
        rows = [l.split("\t") for l in open(tmp + "/o.tsv").read().splitlines()[1:]]
    except FileNotFoundError:
        return []
    ws = [(int(r[6]) * 72 / 300, int(r[7]) * 72 / 300, (int(r[6]) + int(r[8])) * 72 / 300,
           (int(r[7]) + int(r[9])) * 72 / 300, r[11]) for r in rows if len(r) >= 12 and r[11].strip()]
    out = []
    sim = lambda a, b: difflib.SequenceMatcher(None, norm(a).rstrip("-"), b).ratio()
    for w in ws:
        if sim(w[4], "PEDRO") < 0.8:
            continue
        # DUARTE logo à direita na mesma linha ou no começo da linha seguinte
        cand = [c for c in ws if c is not w and sim(c[4], "DUARTE") >= 0.66
                and w[1] - 3 <= c[1] <= w[3] + 15 and abs(c[0] - w[2]) < 250]
        if not cand:
            continue
        nxt = min(cand, key=lambda c: (abs(c[1] - w[1]), abs(c[0] - w[2])))
        if nxt:
            for c in (w, nxt):
                cx, cy = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
                if not any(a[0] - 2 <= cx <= a[2] + 2 and a[1] - 2 <= cy <= a[3] + 2 for a in ja):
                    out.append(c)
    return out


def main():
    if len(sys.argv) < 4:
        sys.exit("GRIFO_FALHA argumentos insuficientes")
    modo = sys.argv[1]
    if modo == "png":
        from PIL import Image, ImageDraw
        pdf, pag, out = sys.argv[2], int(sys.argv[3]), sys.argv[4]
        S = 150 / 72
        base = out[:-4] + "_tmp"
        subprocess.run(["pdftoppm", "-f", str(pag), "-l", str(pag), "-r", "150", "-png", "-singlefile", pdf, base], check=True)
        im = Image.open(base + ".png").convert("RGBA")
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        cx = caixas(pdf, pag)
        for x0, y0, x1, y1, _ in cx:
            d.rectangle([x0 * S - 2, y0 * S - 1, x1 * S + 2, y1 * S + 1], fill=(255, 230, 0, 120))
        Image.alpha_composite(im, ov).convert("RGB").save(out)
        os.remove(base + ".png")
        print(f"GRIFO_OK {out} grifos={len(cx)} palavras")
    elif modo == "pdf":
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject
        src, out = sys.argv[2], sys.argv[3]
        r = PdfReader(src)
        w = PdfWriter(clone_from=r)
        total = 0
        for i, page in enumerate(w.pages):
            mb = page.mediabox
            top, left = float(mb.top), float(mb.left)
            for x0, y0, x1, y1, _ in caixas(src, i + 1):
                X0, X1 = left + x0 - 1, left + x1 + 1
                Y0, Y1 = top - y1 - 0.5, top - y0 + 0.5
                ann = DictionaryObject({
                    NameObject("/Type"): NameObject("/Annot"),
                    NameObject("/Subtype"): NameObject("/Highlight"),
                    NameObject("/Rect"): ArrayObject([FloatObject(v) for v in (X0, Y0, X1, Y1)]),
                    NameObject("/QuadPoints"): ArrayObject([FloatObject(v) for v in (X0, Y1, X1, Y1, X0, Y0, X1, Y0)]),
                    NameObject("/C"): ArrayObject([FloatObject(1), FloatObject(0.9), FloatObject(0)]),
                    NameObject("/CA"): FloatObject(0.5),
                    NameObject("/F"): NumberObject(4),
                    NameObject("/Contents"): TextStringObject("Pedro Duarte"),
                })
                w.add_annotation(page_number=i, annotation=ann)
                total += 1
        with open(out, "wb") as f:
            w.write(f)
        print(f"GRIFO_OK {out} grifos={total} palavras")
    else:
        sys.exit("GRIFO_FALHA modo deve ser png ou pdf")


main()
