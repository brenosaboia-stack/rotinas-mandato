#!/usr/bin/env python3
"""Baixa a edição do dia do DCM-RJ e extrai trechos candidatos para triagem.
Uso: python3 -I dcm_check.py [AAAA-MM-DD] [pasta_de_trabalho]"""
import os, re, subprocess, sys, unicodedata, datetime

SITE = "https://dcmdigital.camara.rj.gov.br/"
INTERMEDIATE_HOST = "aplicnt.camara.rj.gov.br"
target = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
work = sys.argv[2] if len(sys.argv) > 2 else os.path.expanduser("~/dcm_run")
os.makedirs(work, exist_ok=True)
y, m, d = target.split("-")
br_date = f"{d}/{m}/{y}"


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


# 1. Cadeia de certificados: o servidor do DCM não envia o intermediário da Sectigo.
#    Copia o intermediário do servidor aplicnt da própria Câmara (que envia a cadeia completa).
bundle = os.path.join(work, "bundle.pem")
base_ca = os.environ.get("SSL_CERT_FILE") or os.path.expanduser("~/.ccr/ca-bundle.crt")
if not os.path.exists(base_ca):
    base_ca = "/etc/ssl/certs/ca-certificates.crt"
proxy = re.sub(r"^https?://", "", os.environ.get("HTTPS_PROXY", os.environ.get("https_proxy", ""))).rstrip("/")
cmd = ["openssl", "s_client", "-connect", f"{INTERMEDIATE_HOST}:443", "-servername", INTERMEDIATE_HOST, "-showcerts"]
if proxy:
    cmd[2:2] = ["-proxy", proxy]
certs = []
for _ in range(4):  # a leitura da cadeia falha de vez em quando; tenta de novo
    try:
        chain = sh(cmd, input="", timeout=40).stdout
    except subprocess.TimeoutExpired:
        chain = ""
    certs = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", chain, re.S)
    if len(certs) >= 2:
        break
with open(bundle, "w") as f:
    f.write(open(base_ca).read() + "\n" + "\n".join(certs[1:]) + "\n")


def get(url, out):
    r = sh(["curl", "-sS", "-L", "-m", "120", "--cacert", bundle, "-o", out, "-w", "%{http_code}", url])
    if r.returncode != 0 or not r.stdout.startswith("2"):
        sys.exit(f"ERRO_DOWNLOAD {url} curl={r.returncode} http={r.stdout} {r.stderr.strip()}")


# 2. Página inicial: edição atual e data
idx = os.path.join(work, "index.html")
get(SITE, idx)
page = open(idx, encoding="utf-8", errors="replace").read()
flat = re.sub(r"\s+", " ", page)
ed = re.search(r'id="edAtual">\s*Última Edição:\s*(\d+)\s*</span>\s*<span>\s*-\s*(\d{2}/\d{2}/\d{4})', flat)
if not ed:
    sys.exit("ERRO_ESTRUTURA não encontrei 'Última Edição' na página inicial; verificar manualmente")
edicao, data_ed = ed.group(1), ed.group(2)
print(f"ULTIMA_EDICAO={edicao} DATA={data_ed} ALVO={br_date}")
if data_ed != br_date:
    print("STATUS=NAO_PUBLICADO")
    sys.exit(0)
print("STATUS=PUBLICADO")

pdfs = []
for p in re.findall(r'viewer\.html\?file=\.\./(storage/files/[^"\s]+?\.pdf)', page):
    if p not in pdfs:
        pdfs.append(p)
if not pdfs:
    sys.exit("ERRO_ESTRUTURA edição publicada mas nenhum link de PDF encontrado")


def norm(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").upper()


def clean(s):
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"(\d)- (\d)", r"\1-\2", s)
    return re.sub(r"(\w)- ([a-zà-ú])", r"\1\2", s)  # desfaz hifenização de fim de linha


def page_text(pdf, p):
    """Texto da página na ordem de leitura: separa as duas colunas do diário pelo layout."""
    lay = sh(["pdftotext", "-layout", "-f", str(p), "-l", str(p), pdf, "-"]).stdout
    lines = lay.split("\n")
    W = max((len(l) for l in lines), default=0)
    filled = [l for l in lines if l.strip()]
    if W < 60 or not filled:
        return sh(["pdftotext", "-f", str(p), "-l", str(p), pdf, "-"]).stdout
    best = (None, -1)
    for pos in range(int(W * 0.35), int(W * 0.65)):
        c = sum(1 for l in lines if len(l) <= pos or (l[pos] == " " and l[pos - 1] == " "))
        if c > best[1]:
            best = (pos, c)
    if best[1] < 0.8 * len(lines):  # página sem duas colunas nítidas
        return "\n".join(l for l in lay.split("\n") if not HEADER.match(l))
    pos = best[0]
    cols = [l[:pos] for l in lines] + [""] + [l[pos:] for l in lines]
    return "\n".join(l for l in cols if not HEADER.match(l))


# Cabeçalho e rodapé de página do DCM, que a extração mistura no meio do texto
HEADER = re.compile(r"^\s*(Ano [IVXLC]+|Rio de Janeiro|(Segunda|Terça|Quarta|Quinta|Sexta)-feira.*|Sábado.*|"
                    r"Domingo.*|\d+º? de [a-zç]+ de \d{4}|N[º°] ?\d+|\d+ N[º°]|ID: ?\S+.*|\d{1,3})\s*$")


EXCL_SECTIONS = ("COMISSOES ESPECIAIS", "FRENTES PARLAMENTARES", "COMISSOES PERMANENTES")
EXCL_HINTS = ("RELATOR", "MEMBRO", "MEMBROS", "PRESIDENTE / PROPONENTE", "FAVORAVEL", "CONTRARIO",
              "PARECER", "COMISSAO DE ", "COMISSAO PERMANENTE", "FRENTE PARLAMENTAR", "VOTO DO RELATOR",
              "COMISSAO DE REPRESENTACAO", "COMISSAO ESPECIAL", "VICE-PRESIDENTE", "VOGAL")

for n, rel in enumerate(pdfs, 1):
    pdf = os.path.join(work, f"dcm_{edicao}_{n}.pdf")
    get(SITE + rel, pdf)
    print(f"\nPDF{n}={SITE}{rel}")
    print(f"LINK_LEITURA={SITE}web/viewer.html?file=../{rel}")
    info = sh(["pdfinfo", pdf]).stdout
    pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    texts = [page_text(pdf, p) for p in range(1, pages + 1)]
    full_chars = sum(len(t) for t in texts)
    print(f"PAGINAS={pages} CARACTERES={full_chars}")
    if full_chars < 2000:
        print("ALERTA texto quase vazio: PDF pode ser imagem; verificar páginas com a ferramenta Read")
    with open(os.path.join(work, f"dcm_{edicao}_{n}.txt"), "w") as f:
        for p, t in enumerate(texts, 1):
            f.write(f"\n\n##### PAGINA {p} #####\n{t}")

    # Página a partir da qual começam os quadros fixos (comissões especiais, frentes, permanentes)
    tail_start = None
    for p, t in enumerate(texts, 1):
        head = norm(t[:400])
        if any(h in head for h in EXCL_SECTIONS):
            tail_start = p
            break

    print("\n=== A. MENCOES A PEDRO DUARTE ===")
    tail_hits = []
    for p, t in enumerate(texts, 1):
        nt = norm(t)
        last_end = -1
        for mm in re.finditer(r"PEDRO\s+DUARTE", nt):
            if mm.start() < last_end:  # já coberto pelo trecho anterior
                continue
            in_tail = bool(tail_start and p >= tail_start)
            if in_tail:
                tail_hits.append(p)
                last_end = mm.end() + 50
                continue
            before, after = 700, 500
            a, b = max(0, mm.start() - before), min(len(t), mm.end() + after)
            last_end = b
            ctx = clean(t[a:b])
            nctx = norm(ctx)
            flags = []
            if tail_start and p >= tail_start:
                flags.append("QUADRO_FIXO_COMISSOES_FRENTES")
            hits = [h for h in EXCL_HINTS if h in nctx]
            if hits:
                flags.append("INDICIOS_EXCLUSAO:" + ",".join(hits))
            if re.search(r"(VEREADORES|PRESENTES|AUSENTES)[^.]{0,40}:|ZICO|POUBEL", nctx) and nctx.count(",") > 8:
                flags.append("LISTA_NOMINAL")
            print(f"\n[pag {p}] flags={flags or ['NENHUM']}\n{ctx}")

    if tail_hits:
        print(f"\n[quadros fixos de comissões especiais, frentes parlamentares e comissões permanentes] "
              f"{len(tail_hits)} menções nas páginas {sorted(set(tail_hits))}: ignoradas por regra, não listar.")

    print("\n=== B. PODER EXECUTIVO (OFICIOS GP / MENSAGENS / RESPOSTAS) ===")
    allt = "".join(f"\n@@PAG{p}@@\n{t}" for p, t in enumerate(texts, 1))
    # B1. Frase de abertura de cada comunicação do Prefeito (confiável mesmo com texto em duas colunas)
    flat_all = clean(allt)
    print("B0. LEIS PUBLICADAS (número, autor e ementa tirados do próprio texto da lei):")
    for mm in re.finditer(r"(LEI(?: COMPLEMENTAR)? N[º°]\s*[\d\.]+,? DE \d{1,2}º? DE [A-ZÇ]+ DE \d{4})\.? (.{0,1500}?)Autor(?:a|es|as)?: (.+?)\.(?= O PREFEITO| A C[ÂA]MARA| [A-ZÁÉÍÓÚ]{2,}| Art)", flat_all):
        pg = re.findall(r"@@PAG(\d+)@@", flat_all[:mm.start()])
        ementa = re.sub(r"@@PAG\d+@@", " ", mm.group(2)).strip()
        print(f"- [pag {pg[-1] if pg else '?'}] {mm.group(1)} | AUTOR: {mm.group(3)} | EMENTA: {ementa}")
    print("B1. COMUNICACOES DO PREFEITO (sanções, vetos e outras):")
    for mm in re.finditer(r"Dirijo-me a Vossa Excel[êe]ncia para (.{0,2500}?)(?:cuja segunda via|Aproveito o ensejo)", flat_all):
        frase = re.sub(r"@@PAG\d+@@", " ", mm.group(1))
        pg = re.findall(r"@@PAG(\d+)@@", flat_all[:mm.start()])
        pg = pg[-1] if pg else "?"
        kind = "SANCAO" if "sancionei" in frase else ("VETO" if re.search(r"recebimento|vet", frase) else "OUTRO")
        tail = re.sub(r"@@PAG\d+@@", " ", flat_all[mm.end():mm.end() + 4000])
        vt = re.search(r"vetar (integral|parcial)mente", tail)
        if kind == "VETO" and vt:
            kind = f"VETO {vt.group(1).upper()}"
        pl = re.search(r"(Projeto de (?:Lei|Decreto Legislativo|Emenda)[^,]{0,40}?n[º°]\s*[\dA-Z\-\.]+(?:/\d{4}|, de \d{4})?)", frase)
        autor = re.search(r"de autoria d[oa]s? (.+?)(?:, que|, “| que “)", frase)
        ementa = re.search(r"“(.+)”", frase)
        print(f"- [pag {pg}] {kind}")
        print(f"    PL: {pl.group(1) if pl else '?'}")
        print(f"    AUTOR: {autor.group(1) if autor else '?'}")
        print(f"    EMENTA: {ementa.group(1) if ementa else '? (ver frase)'}")
        print(f"    FRASE: {frase}")
    # Mensagens do Executivo que chegam à Câmara (projetos do Prefeito)
    for mm in re.finditer(r"(MENSAGEM\s+N[º°o]\s*\d+[^@]{0,3000})", flat_all):
        msg = re.sub(r"@@PAG\d+@@", " ", mm.group(1))
        print(f"- MENSAGEM DO EXECUTIVO (texto inicial): {msg[:2000]}")
    print("B2. BLOCOS POR NUMERO DE OFICIO E RESPOSTAS A REQUERIMENTOS DE INFORMACOES:")
    starts = [(mm.start(), mm.group(0)) for mm in re.finditer(
        r"OF[IÍ]CIO GP N[º°o]\s*\d+/CMRJ|MENSAGEM\s+N[º°o]\s*\d+|Of[ií]cio CVL/CGALP[^\n]*N[º°o]\s*\d+/\d+", allt)]
    seen = set()
    for i, (pos, label) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else min(len(allt), pos + 4000)
        block = allt[pos:min(end, pos + 4000)]
        pg = re.findall(r"@@PAG(\d+)@@", allt[:pos])
        pg = pg[-1] if pg else "?"
        body = clean(re.sub(r"@@PAG\d+@@", " ", block))
        key = label + body[:200]
        if key in seen:
            continue
        seen.add(key)
        if label.upper().startswith("OF") and "CVL" in label.upper():
            ri = re.search(r"Requerimento de Informa[çc][õo]es n[°º]\s*([\d/]+)[^A-Z]{0,80}?Vereador\(a\)\s*([A-ZÀ-Úa-zà-ú\. ]+?)(?:,|\s+sirvo)", body)
            print(f"[pag {pg}] {label} | RESPOSTA A RI {ri.group(1) if ri else '?'} de {ri.group(2).strip() if ri else '?'}")
        else:
            print(f"\n[pag {pg}] {label}\n{body[:2000] if label.upper().startswith('MENSAGEM') else body[:600]}")

    print("\n=== D. PROJETOS CITADOS NA EDICAO (numero, autor e ementa achados no proprio DCM) ===")
    TIPOS = (r"(PROJETO DE LEI COMPLEMENTAR|PROJETO DE LEI|PROJETO DE DECRETO LEGISLATIVO|PROJETO DE RESOLU[ÇC][ÃA]O|"
             r"PROJETO DE EMENDA [ÀA] LEI ORG[ÂA]NICA|PROPOSTA DE EMENDA [ÀA] LEI ORG[ÂA]NICA)")
    ref = re.compile(TIPOS + r"\s+N[º°o]\.?\s*(\d[\d\.]*(?:\s?-\s?[A-Z]\b)?)\s*(?:/\s*(\d{4})|,?\s*de\s+(\d{4}))", re.I)
    q_ementa = re.compile(r"^[^“]{0,350}?\bque\s*[“\"](.+?)(?:[”\"](?=\s*[\.,;:]|\s*PARECER|\s*AUTOR|\s*RELATOR|\s*\(|\s*$)|(?<=\.)[”\"])", re.I)
    h_ementa = re.compile(r"^\s*(?:\(\.\.\.\)\s*)?([A-ZÀ-Ú“\"][^a-z]{15,1200}?)\s+AUTOR(?:A|ES|AS)?\s*:\s*([^a-z]{3,300}?)(?=\s+(?:DESPACHO|A C[ÂA]MARA|Art\.|JUSTIFICATIVA|SUBSTITUTIVO|\(\.\.\.\)|\(\*\))|\s*$)")
    e_ementa = re.compile(r"^.{0,200}?EMENTA\s*:\s*(.+?)(?=\s+(?:AUTOR|Autor|Art\.|A C[ÂA]MARA))", re.I)
    q_autor = re.compile(r"^.{0,60}?de autoria d[oa]s?\s+(.+?)(?:,?\s+que\b|,\s*[“\"]|,?\s*(?:FAVOR|CONTR|Parecer|PARECER|seguido|pela\b|PELA\b)|(?<!Dr)(?<!Sr)(?<!Sra)\.|;)", re.I)
    projs = {}
    refs = list(ref.finditer(flat_all))
    for i, mm in enumerate(refs):
        tipo = norm(mm.group(1)).replace("PROPOSTA", "PROJETO")
        numero = re.sub(r"[\s\.]", "", mm.group(2)).upper()
        ano = mm.group(3) or mm.group(4)
        key = (tipo, numero, ano)
        nxt = refs[i + 1].start() if i + 1 < len(refs) else len(flat_all)
        win = flat_all[mm.end():min(nxt, mm.end() + 1600)]
        winc = re.sub(r"\s*@@PAG\d+@@\s*", " ", win)
        pg = re.findall(r"@@PAG(\d+)@@", flat_all[:mm.start()])
        pg = pg[-1] if pg else "?"
        d = projs.setdefault(key, {"pags": [], "ementa": None, "autor": None, "fonte": None})
        if pg not in d["pags"]:
            d["pags"].append(pg)
        em = au = None
        for rx, kind in ((q_ementa, "citacao"), (h_ementa, "titulo"), (e_ementa, "campo EMENTA")):
            r = rx.search(winc)
            if r:
                em = r.group(1).strip()
                if kind == "titulo":
                    au = r.group(2).strip()
                break
        if not au:
            r = q_autor.search(winc)
            au = r.group(1).strip() if r else None
        if em and (not d["ementa"] or (kind == "titulo" and d["fonte"] != "titulo")):
            d["ementa"], d["fonte"] = em, f"{kind}, pag {pg}"
        if au and not d["autor"]:
            d["autor"] = au
    sem = []
    for (tipo, numero, ano), d in sorted(projs.items(), key=lambda kv: (kv[0][0], kv[0][2], int(re.sub(r"\D", "", kv[0][1]) or 0))):
        nome = f"{tipo.title()} nº {numero}/{ano}"
        if d["ementa"]:
            print(f"- {nome} | pags {','.join(d['pags'])} | AUTOR: {d['autor'] or '?'} | EMENTA ({d['fonte']}): {d['ementa']}")
        else:
            sem.append(nome)
            print(f"- {nome} | pags {','.join(d['pags'])} | AUTOR: {d['autor'] or '?'} | SEM_EMENTA_NA_EDICAO")
    print(f"TOTAL_PROJETOS={len(projs)} SEM_EMENTA={len(sem)}")

    print("\n=== E. EDITAIS DE CONVOCACAO E PEDIDOS DE EDITAL (comissoes especiais, de representacao, permanentes, audiencias) ===")
    ed_pat = re.compile(r"EDITAL DE CONVOCA[ÇC][ÃA]O|publicar (?:o )?Edital de Convoca[çc][ãa]o|EDITAL DE AUDI[ÊE]NCIA", re.I)
    eds = list(ed_pat.finditer(flat_all))
    vistos = set()
    n_ed = 0
    for i, mm in enumerate(eds):
        pg = re.findall(r"@@PAG(\d+)@@", flat_all[:mm.start()])
        pg = int(pg[-1]) if pg else 0
        if tail_start and pg >= tail_start:
            continue
        pedido = mm.group(0).lower().startswith("publicar")
        fim = eds[i + 1].start() if i + 1 < len(eds) else len(flat_all)
        bloco = flat_all[mm.start():min(fim, mm.start() + 1400)]
        corte = re.search(r"Gabinete da Presid[êe]ncia|Certo de contar|Certa de contar|Tenho a honra", bloco[30:])
        if corte:
            bloco = bloco[:30 + corte.start()]
        bloco = clean(re.sub(r"@@PAG\d+@@", " ", bloco))
        if pedido:
            antes = flat_all[max(0, mm.start() - 600):mm.start()]
            ofs = re.findall(r"OF[ÍI]CIO [A-Z]{2,8} N[º°]\s*\d+/\d{4}", antes)
            ref_of = ofs[-1] if ofs else "ofício ?"
        else:
            r = re.search(r"OF[ÍI]CIO [A-Z]{2,8} N[º°]\s*\d+/\d{4}", bloco)
            ref_of = r.group(0) if r else "sem ofício citado"
        chave = (pedido, bloco[:250])
        if chave in vistos:
            continue
        vistos.add(chave)
        n_ed += 1
        pd = "SIM" if re.search(r"PEDRO\s+DUARTE", norm(bloco)) else "NAO"
        tipo_ed = "PEDIDO DE EDITAL" if pedido else "EDITAL"
        print(f"\n[pag {pg}] {tipo_ed} ({ref_of}) | PEDRO_DUARTE={pd}\n{bloco[:1100]}")
    print(f"TOTAL_EDITAIS_E_PEDIDOS={n_ed}")

    print("\n=== C. MESA DIRETORA E PRESIDENCIA ===")
    pat = re.compile(r"(RESOLU[ÇC][ÃA]O DA MESA DIRETORA N[º°]\s*[\d\.]+[^\n]*|RESOLU[ÇC][ÃA]O\s*“?\"?P”?\"?\s*N[º°]\s*\d+[^\n]*|"
                     r"ATO DA MESA DIRETORA[^\n]*|ATO D[OA] PRESIDENTE[^\n]*|ATO N[º°]\s*\d+[^\n]*|"
                     r"PORTARIA[^\n]{0,40}N[º°]\s*\d+[^\n]*|EDITAL DE CONVOCA[ÇC][ÃA]O|"
                     r"A MESA DIRETORA DA C[ÂA]MARA MUNICIPAL|O PRESIDENTE DA C[ÂA]MARA MUNICIPAL DO RIO DE JANEIRO|"
                     r"DESPACHOS? D[OA] PRESIDENTE[^\n]*|AVISO[^\n]{0,60})")
    for p, t in enumerate(texts, 1):
        if tail_start and p >= tail_start:
            continue
        last = -10**9
        for mm in pat.finditer(t):
            if mm.start() - last < 250:  # evita repetir o mesmo ato (título + preâmbulo)
                continue
            last = mm.start()
            seg = clean(t[mm.start():mm.start() + 1200])
            if re.match(r'RESOLU', mm.group(0)) and 'MESA DIRETORA N' not in mm.group(0):
                r = re.search(r'RESOLVEM?:?\s*(.{0,260})', seg)
                seg = clean(mm.group(0))[:60] + ' | ' + (r.group(1) if r else seg[60:320])
            else:
                seg = seg[:650]
            print(f"[pag {p}] {seg}")
    if tail_start:
        print(f"\nOBS: quadros fixos de comissões/frentes a partir da página {tail_start} foram ignorados na seção C.")
