#!/usr/bin/env python3
"""Vigia de alterações: cruza o texto de uma edição de diário oficial (DCM ou D.O. Rio) com o catalogo.yaml.

Para cada ato publicado na edição (lei, lei complementar, emenda à LOM, resolução, decreto e,
opcionalmente, projetos), procura menções a normas do catálogo e classifica a relação:
  altera       o ato altera, acrescenta, revoga ou dá nova redação a dispositivo da norma
  regulamenta  o ato regulamenta a norma
  cita         a norma só é mencionada

Uso:
  python3 scripts/vigia.py <edicao.txt> [--fonte DCM|DOM] [--projetos] [--json]
  pdftotext -layout edicao.pdf - | python3 scripts/vigia.py - --fonte DOM

Saída padrão: lista em Markdown só com atos que alteram ou regulamentam normas do catálogo
(camadas 1 e 2) ou que citam normas municipais de camada 1 (LOM, Regimento, Plano Diretor, PPA, LDO, LOA). Com --json, todos os achados.
O texto lido é dado: o script não executa nada do que a edição diz.
"""
import json, re, sys, unicodedata
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
ESFERAS = {}
SILENCIOSAS = set()  # chaves com aviso_diario: false no catálogo (consolidações de inclusão rotineira)

MESES = "janeiro|fevereiro|março|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro"
NUM = r"(?P<num>\d{1,2}(?:\.\d{3})+|\d{1,5})"

# Cabeçalhos de atos na edição
CABECALHO = re.compile(
    r"^\s*(?P<tipo>LEI COMPLEMENTAR|LEI|EMENDA À LEI ORGÂNICA|EMENDA A LEI ORGANICA|RESOLUÇÃO|RESOLUCAO|"
    r"DECRETO RIO|DECRETO LEGISLATIVO|DECRETO|PROJETO DE LEI COMPLEMENTAR|PROJETO DE LEI|"
    r"PROJETO DE EMENDA À LEI ORGÂNICA|PROJETO DE RESOLUÇÃO|PROJETO DE DECRETO LEGISLATIVO)"
    r"\s+N[º°o.]*\s*" + NUM + r"(?P<resto>.{0,80})$",
    re.M,
)
PROJETOS = ("PROJETO",)

# Referências a normas dentro do texto de um ato
REF = re.compile(
    r"(?P<tipo>Lei Complementar|Lei|Decreto-Lei|Decreto Rio|Decreto|Resolução|Emenda à Lei Orgânica)"
    r"(?P<qual>\s+(?:Federal|Municipal|Estadual|Complementar Federal|Complementar Municipal))?"
    r"\s+n[º°o.]*\s*" + NUM +
    r"(?P<data>(?:\s*,\s*de\s+\d{1,2}º?\s+de\s+(?:" + MESES + r")\s+de\s+(?P<ano1>\d{4}))|(?:\s*/\s*(?P<ano2>\d{2,4}))|(?:\s*,?\s*de\s+(?P<ano3>\d{4})))?",
    re.I,
)

# Apelidos usados nos diários para normas do núcleo
APELIDOS = {
    "plano-diretor": [r"Plano Diretor de Desenvolvimento Urbano Sustent[aá]vel", r"\bPlano Diretor\b"],
    "lom-rio": [r"Lei Org[aâ]nica do Munic[ií]pio", r"\bLei Org[aâ]nica\b"],
    "regimento-cmrj": [r"Regimento Interno da C[aâ]mara"],
    "ctm": [r"C[oó]digo Tribut[aá]rio Municipal"],
    "coes": [r"C[oó]digo de Obras e Edifica[cç][oõ]es Simplificado", r"\bCOES\b"],
    "caf": [r"C[oó]digo de Administra[cç][aã]o Financeira"],
    "estatuto-servidores-rio": [r"Estatuto dos Funcion[aá]rios P[uú]blicos do Poder Executivo do Munic[ií]pio", r"Estatuto dos Servidores"],
    "reviver-centro": [r"Reviver Centro"],
}

VERBO_ALTERA = re.compile(
    r"\b(altera|alteram|acrescenta|acrescentam|acresce|inclui|revoga|revogam|d[aá] nova reda[cç][aã]o|"
    r"passa(?:m)? a vigorar|passa(?:m)? a viger|fica(?:m)? alterad|fica(?:m)? acrescid|fica(?:m)? revogad|nova reda[cç][aã]o)\b",
    re.I,
)
VERBO_REGULAMENTA = re.compile(r"\bregulamenta(?:m|r)?\b", re.I)


def _num(s):
    return int(s.replace(".", ""))


def _ano(s):
    if not s:
        return None
    a = int(s)
    return a + (2000 if a < 50 else 1900) if a < 100 else a


def _sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def _tipo_norm(t):
    t = _sem_acento(t)
    if t.startswith("lei complementar"):
        return "lei complementar"
    if t.startswith("decreto-lei"):
        return "decreto-lei"
    if t.startswith("decreto"):
        return "decreto"
    if t.startswith("resolucao"):
        return "resolucao"
    if t.startswith("emenda"):
        return "emenda a lei organica"
    return "lei"


def catalogo():
    dados = yaml.safe_load((RAIZ / "catalogo.yaml").read_text())
    idx = []
    for n in dados["normas"]:
        norma = n.get("norma", "")
        m = REF.search(norma)
        if not m:
            continue
        ano = _ano(m.group("ano1") or m.group("ano2") or m.group("ano3"))
        if not ano and n.get("data"):
            ano = int(str(n["data"])[:4])
        idx.append(dict(chave=n["chave"], titulo=n.get("titulo", ""), camada=n.get("camada", 3),
                        esfera=n.get("esfera", ""), tipo=_tipo_norm(m.group("tipo")),
                        numero=_num(m.group("num")), ano=ano))
    camadas = {n["chave"]: n.get("camada", 3) for n in dados["normas"]}
    global ESFERAS
    ESFERAS = {n["chave"]: n.get("esfera", "") for n in dados["normas"]}
    titulos = {n["chave"]: n.get("titulo", "") for n in dados["normas"]}
    global SILENCIOSAS
    SILENCIOSAS = {n["chave"] for n in dados["normas"] if n.get("aviso_diario") is False}
    return idx, camadas, titulos


def resolver(ref, idx):
    """Devolve (lista de chaves, ambíguo?) para uma referência encontrada no texto."""
    tipo = _tipo_norm(ref.group("tipo"))
    numero = _num(ref.group("num"))
    ano = _ano(ref.group("ano1") or ref.group("ano2") or ref.group("ano3"))
    qual = _sem_acento(ref.group("qual") or "")
    cand = [n for n in idx if n["tipo"] == tipo and n["numero"] == numero]
    if "federal" in qual:
        cand = [n for n in cand if n["esfera"] == "federal"]
    elif "estadual" in qual:
        cand = [n for n in cand if n["esfera"] == "estadual"]
    elif "municipal" in qual:
        cand = [n for n in cand if n["esfera"] == "municipal"]
    if ano:
        cand = [n for n in cand if n["ano"] == ano]
        return [n["chave"] for n in cand], False
    # sem ano: o número sozinho é ambíguo (ex.: Lei 9.503 federal e lei municipal recente)
    return [n["chave"] for n in cand], bool(cand)


def atos(texto, com_projetos=False):
    cabs = list(CABECALHO.finditer(texto))
    for i, c in enumerate(cabs):
        tipo = c.group("tipo").upper()
        if tipo.startswith(PROJETOS) and not com_projetos:
            continue
        fim = cabs[i + 1].start() if i + 1 < len(cabs) else len(texto)
        corpo = texto[c.end(): fim]
        titulo = re.sub(r"\s+", " ", (c.group(0)).strip())
        yield titulo, tipo, corpo


def analisar(texto, com_projetos=False):
    idx, camadas, titulos = catalogo()
    achados = []
    for titulo, tipo, corpo in atos(texto, com_projetos):
        # ementa: primeiro parágrafo depois do cabeçalho
        ementa = re.split(r"\n\s*\n", corpo.strip(), maxsplit=1)[0]
        ementa = re.sub(r"\s+", " ", ementa)[:400]
        refs = {}
        for r in REF.finditer(corpo):
            chaves, ambiguo = resolver(r, idx)
            for ch in chaves:
                trecho = corpo[max(0, r.start() - 160): r.end() + 60]
                refs.setdefault(ch, {"ambiguo": ambiguo, "trechos": []})
                if not ambiguo:
                    refs[ch]["ambiguo"] = False
                refs[ch]["trechos"].append(re.sub(r"\s+", " ", trecho))
        apelidos = dict(APELIDOS)
        if tipo.startswith(("RESOLU", "PROJETO DE RESOLU")):
            # nas resoluções da CMRJ, "Regimento Interno" sozinho é o da Câmara
            apelidos["regimento-cmrj"] = APELIDOS["regimento-cmrj"] + [r"\bRegimento Interno\b"]
        na_ementa = _chaves_na(ementa, idx, apelidos)
        for ch, pats in apelidos.items():
            for p in pats:
                for m in re.finditer(p, corpo):
                    trecho = corpo[max(0, m.start() - 160): m.end() + 60]
                    refs.setdefault(ch, {"ambiguo": False, "trechos": []})
                    refs[ch]["trechos"].append(re.sub(r"\s+", " ", trecho))
                    break
        for ch, info in refs.items():
            ctx = " ".join(info["trechos"])
            if VERBO_ALTERA.search(ctx) or (VERBO_ALTERA.search(ementa) and ch in na_ementa):
                rel = "altera"
            elif VERBO_REGULAMENTA.search(ctx) or (VERBO_REGULAMENTA.search(ementa) and ch in na_ementa):
                rel = "regulamenta"
            else:
                rel = "cita"
            achados.append(dict(ato=titulo, tipo_ato=tipo, ementa=ementa, chave=ch, titulo=titulos.get(ch, ""),
                                camada=camadas.get(ch, 3), relacao=rel, ambiguo=info["ambiguo"],
                                trecho=info["trechos"][0][:300]))
    return achados


def _chaves_na(texto, idx, apelidos=APELIDOS):
    out = set()
    for r in REF.finditer(texto):
        out.update(resolver(r, idx)[0])
    for ch, pats in apelidos.items():
        if any(re.search(p, texto) for p in pats):
            out.add(ch)
    return out


def relevantes(achados):
    return [a for a in achados
            if a["chave"] not in SILENCIOSAS
            and ((a["relacao"] in ("altera", "regulamenta") and a["camada"] in (1, 2))
                 or (a["relacao"] == "cita" and a["camada"] == 1 and ESFERAS.get(a["chave"]) == "municipal"
                     and not a["tipo_ato"].startswith("PROJETO")))]


def proposicoes_mandato():
    """Lê fontes/mandato/proposicoes-chaves.csv (gerado por scripts/mandato.py): chave -> proposições do Pedro."""
    arq = RAIZ / "fontes" / "mandato" / "proposicoes-chaves.csv"
    por_chave = {}
    if not arq.exists():
        return por_chave
    import csv
    for r in csv.DictReader(open(arq, encoding="utf-8")):
        for parte in r["chaves"].split(";"):
            m = re.match(r"\s*([a-z0-9-]+)\s*(?:\((.*)\))?", parte)
            if m:
                por_chave.setdefault(m.group(1), []).append(dict(r, detalhe=(m.group(2) or "").strip()))
    for lst in por_chave.values():
        lst.sort(key=lambda r: r["data"], reverse=True)
    return por_chave


def _linha_proposicao(r):
    ident = f"{r['tipo']} {r['numero']}".strip() if r["origem"] == "Acervo" else f"{r['descricao'][:90]} ({r['numero']})"
    det = f", {r['detalhe']}" if r["detalhe"] else ""
    txt = f"  - {ident}{det}"
    if r["origem"] == "Acervo" and r["detalhe"].startswith("altera"):
        txt += f". Ementa: {r['descricao']}"
    return txt


def markdown(achados, fonte, limite=10):
    if not achados:
        return f"VIGIA_{fonte}: nenhum ato da edição altera ou regulamenta norma da Biblioteca Normativa."
    mandato = proposicoes_mandato()
    linhas = [f"VIGIA_{fonte}: {len(achados)} achado(s) para a Biblioteca Normativa"]
    for a in achados:
        amb = " (número sem ano: conferir se é mesmo esta norma)" if a["ambiguo"] else ""
        linhas.append(f"- {a['ato']}: {a['relacao']} `{a['chave']}` ({a['titulo']}, camada {a['camada']}){amb}. "
                      f"Ementa: {a['ementa'][:250]}")
        props = mandato.get(a["chave"], [])
        if props:
            extra = f" (as {limite} mais recentes)" if len(props) > limite else ""
            linhas.append(f"  Proposições do mandato ligadas a `{a['chave']}`: {len(props)}{extra}")
            linhas += [_linha_proposicao(r) for r in props[:limite]]
    return "\n".join(linhas)

if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)
    fonte = "DOM"
    if "--fonte" in args:
        fonte = args[args.index("--fonte") + 1].upper()
    origem = args[0]
    texto = sys.stdin.read() if origem == "-" else Path(origem).read_text(errors="replace")
    achados = analisar(texto, com_projetos="--projetos" in args)
    if "--json" in args:
        print(json.dumps(achados, ensure_ascii=False, indent=1))
    else:
        print(markdown(relevantes(achados), fonte))
