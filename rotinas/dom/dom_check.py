#!/usr/bin/env python3
"""Verificação diária do Diário Oficial do Município do Rio (DOM, doweb.rio.rj.gov.br) para o Mandato Pedro Duarte.

Uso:
  python3 -I dom_check.py run [AAAA-MM-DD] [pasta]          -> baixa a edição da data e lista os candidatos
  python3 -I dom_check.py png PDF PAGINA SAIDA.png          -> página inteira em PNG, com PEDRO DUARTE grifado
  python3 -I dom_check.py pdf PDF PAG_INI PAG_FIM SAIDA.pdf -> páginas originais, com PEDRO DUARTE grifado
Requer: pip install --break-system-packages pymupdf
"""
import json, os, re, sys, time, unicodedata, urllib.request, datetime, warnings

warnings.filterwarnings("ignore")
import pymupdf as fitz

BASE = "https://doweb.rio.rj.gov.br"
API_EDICOES = BASE + "/apifront/portal/edicoes/ultimas_edicoes"
API_DOWNLOAD = BASE + "/portal/edicoes/download/{}"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
GUTTER = 392.0
SUPLEMENTOS_IGNORADOS = ("multas smtr", "escala de servico")


def nz(s):
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def http(url, binario=False, timeout=180, tentativas=6):
    erro = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
            if not binario:
                data = data.decode("utf-8", "replace")
                if "Request Rejected" in data[:300]:
                    raise RuntimeError("WAF rejeitou a requisição")
            elif len(data) < 5000 and b"Request Rejected" in data:
                raise RuntimeError("WAF rejeitou o download")
            return data
        except Exception as e:  # noqa: BLE001
            erro = e
            time.sleep(15 * (i + 1))  # o WAF da Prefeitura bloqueia rajadas; esperar mais a cada tentativa
    raise RuntimeError(f"{url}: {erro}")


# ---------------------------------------------------------------- extração por coluna
MOBILIARIO = re.compile(
    r"^(di[aá]rio oficial do munic|d\.?o\.?\s?rio\b|ano\s+[ivxl]+\s*[•·]|a capa do di[aá]rio|www\.|"
    r"p[aá]gina\s+\d+|\d{1,3}\s*$|(segunda|ter[cç]a|quarta|quinta|sexta)-feira, \d|s[aá]bado, \d|domingo, \d|"
    r"assinado digitalmente|data: |c[oó]digo de autentica)", re.I)
RX_TABELA_NUM = re.compile(r"^[\s\d.,%/()\-–R$]+$")
RX_HEADER_TOPO = re.compile(
    r"^(ATOS DO PREFEITO|DESPACHOS DO PREFEITO|SECRETARIA\b|CONTROLADORIA|PROCURADORIA|GABINETE DO PREFEITO|"
    r"FUNDA[CÇ][AÃ]O|INSTITUTO (?:PEREIRA|RIO|MUNICIPAL|DE PREVID|FUNDA)|COMPANHIA\b|EMPRESA (?:MUNICIPAL|P[UÚ]BLICA|DISTRIBUIDORA|DE TURISMO)|GUARDA MUNICIPAL|RIO-[AÁ]GUAS|PREVI-RIO|IMPRENSA DA CIDADE|"
    r"CET-RIO|COMLURB|GEO-RIO|IPLANRIO|MULTIRIO|RIOFILME|RIOTUR|RIOSA[UÚ]DE|RIOLUZ|RIO-URBE|MOBI-RIO|CDURP|"
    r"PLANET[AÁ]RIO|SUBPREFEITURA|AG[EÊ]NCIA\b|CCPAR\b|CENTRO DE OPERA|TRIBUNAL|C[AÂ]MARA MUNICIPAL|"
    r"FOR[CÇ]A MUNICIPAL|CASA CIVIL|ESCRIT[OÓ]RIO)")
RX_HEADER_UNID = re.compile(
    r"^(SUBSECRETARIA|COORDENADORIA|SUPERINTEND[EÊ]NCIA|DIRETORIA|DESPACHOS? D[OA]|ADMINISTRA[CÇ][AÃ]O SETORIAL|"
    r"GER[EÊ]NCIA|ASSESSORIA|CHEFIA|DEPARTAMENTO|N[UÚ]CLEO|COORDENA[CÇ][AÃ]O|COMISS[AÃ]O|SECRETARIA EXECUTIVA|"
    r"ATOS D[OA]S? |EXPEDIENTE\b|OUTROS\b|AVISOS\b|EDITAIS\b|LICITA[CÇ][OÕ]ES\b)")
RX_ATO = re.compile(
    r"^\s*(LEI\b|PORTARIA|DECRETO|RESOLU[CÇ][AÃ]O|DELIBERA[CÇ][AÃ]O|INSTRU[CÇ][AÃ]O NORMATIVA|ATO NORMATIVO|"
    r"EXTRATO|AVISO|EDITAL|ATA DE REGISTRO|TERMO ADITIVO|TERMO DE|CONTRATO\b|CONV[EÊ]NIO|ACORDO|ORDEM DE SERVI[CÇ]O|"
    r"COMUNICADO|RETIFICA[CÇ][AÃ]O|ERRATA|HOMOLOGA[CÇ][AÃ]O|ADJUDICA[CÇ][AÃ]O|RESULTADO|ANULA[CÇ][AÃ]O|"
    r"REVOGA[CÇ][AÃ]O|DISPENSA|INEXIGIBILIDADE|CHAMAMENTO|LICITA[CÇ][AÃ]O|PREG[AÃ]O|CONCORR[EÊ]NCIA|LEIL[AÃ]O|"
    r"CREDENCIAMENTO|MANIFESTA[CÇ][AÃ]O DE INTERESSE|PROCEDIMENTO DE MANIFESTA|CONSULTA P[UÚ]BLICA|AUDI[EÊ]NCIA P[UÚ]BLICA|"
    r"PROCESSO\s+N|ATO\s+D|APOSTILA|DESPACHO|EXPEDIENTE)", re.I)
RX_SPLIT = re.compile(
    r"(?=(?:EXTRATO D|AVISO DE |TERMO ADITIVO N|RESULTADO D|HOMOLOGA[CÇ][AÃ]O|"
    r"EDITAL D|ATA DE REGISTRO DE PRE[CÇ]OS|EXPEDIENTE DE \d|EXPEDIENTE DO DIA|DESPACHO D[OA] |"
    r"PORTARIA [\"“A-Z]|DECRETO RIO N[ºo°] ?\d+ DE \d{1,2}[º°]? DE [A-ZÇ]+ DE \d{4} |RESOLU[CÇ][AÃ]O [\"“A-Z]{2,}|INSTRU[CÇ][AÃ]O NORMATIVA|DELIBERA[CÇ][AÃ]O [A-Z]))")


def blocos(pag):
    esq, dir_, cheio = [], [], []
    for b in pag.get_text("blocks"):
        x0, y0, x1, y1, t = b[:5]
        if not t.strip():
            continue
        if x1 <= GUTTER + 10:
            esq.append((y0, x0, t))
        elif x0 >= GUTTER - 10:
            dir_.append((y0, x0, t))
        elif x1 - x0 > 500:
            cheio.append((y0, x0, t))
        else:
            (esq if (x0 + x1) / 2 < GUTTER else dir_).append((y0, x0, t))
    for L in (cheio, esq, dir_):
        L.sort()
    return cheio + esq + dir_


def limpar(t):
    t = t.replace(chr(0xAD), "").replace(chr(0xFEFF), "")
    t = re.sub(r"-\n(?=[a-zà-ú])", "", t)
    t = re.sub(r"\n+", " ", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def eh_header(s):
    if not s or len(s) > 110:
        return None
    letras = re.sub(r"[^A-Za-zÀ-Úà-ú]", "", s)
    if len(letras) < 4 or letras != letras.upper():
        return None
    if re.search(r"\bN[oº°]\s*\d", s) or re.search(r"\d{4}", s):
        return None
    if RX_HEADER_TOPO.match(s):
        return "topo"
    if RX_HEADER_UNID.match(s):
        return "unidade"
    return None


RX_NORMA = re.compile(r"^\s*(LEI\b|DECRETO|RESOLU[CÇ][AÃ]O|PORTARIA|INSTRU[CÇ][AÃ]O NORMATIVA|DELIBERA[CÇ][AÃ]O)", re.I)


def norma_real(t):
    """Distingue o ato normativo publicado de uma citação dele dentro de outro ato."""
    cab = t[:220]
    if not re.search(r"\b(DE|EM) \d{1,2}[º°]? DE [A-ZÇa-zç]+ DE \d{4}|\b\d{2}/\d{2}/\d{4}", cab):
        return False
    return bool(re.search(r"no uso d|decreta|resolve|faco saber|sanciono|promulgo|considerando|torna public|determin",
                          nz(t[:2500])))


def extrair(pdf):
    doc = fitz.open(pdf)
    atos, paginas = [], []
    topo = unid = atual = None
    for i in range(doc.page_count):
        txt_pag = []
        for _, _, raw in blocos(doc[i]):
            s = limpar(raw)
            if not s or MOBILIARIO.match(s) or (RX_TABELA_NUM.match(s) and len(s) < 200):
                continue
            txt_pag.append(s)
            if i == 0:  # capa
                continue
            h = eh_header(s)
            if h == "topo":
                topo, unid, atual = s, None, None
                continue
            if h == "unidade":
                unid, atual = s, None
                continue
            partes = [x.strip() for x in RX_SPLIT.split(s) if x and x.strip()] or [s]
            for k, frag in enumerate(partes):
                if k > 0 or atual is None or RX_ATO.match(frag):
                    atual = {"pagina": i + 1, "pag_fim": i + 1, "orgao": topo, "unidade": unid, "texto": frag}
                    atos.append(atual)
                elif len(atual["texto"]) < 12000:
                    atual["texto"] += " " + frag
                    atual["pag_fim"] = i + 1
        paginas.append("\n".join(txt_pag))
    n = doc.page_count
    fundidos = []
    for a in atos:
        if fundidos and RX_NORMA.match(a["texto"]) and not norma_real(a["texto"]):
            ant = fundidos[-1]
            ant["texto"] += " " + a["texto"]
            ant["pag_fim"] = a["pag_fim"]
            continue
        fundidos.append(a)
    atos = [a for a in fundidos if len(a["texto"]) >= 60]
    doc.close()
    return atos, paginas, n


# ---------------------------------------------------------------- taxonomia
def T(*termos):
    return re.compile(r"\b(" + "|".join(termos) + r")\b")


# Cada tema: (peso, termos fortes, termos fracos, contexto exigido para os fracos).
# Termos fracos (praça, parque, frota, câmeras...) aparecem em endereços e textos-padrão; só contam com o contexto.
TEMAS = {
    "transporte": (22, T(
        r"vlt", r"brt", r"sppo", r"bilhetagem(?: digital| eletronica)?", r"jae", r"bilhete unico", r"terminais? (?:de onibus|rodoviari\w+|intermoda\w+|de integracao)",
        r"terminal gentileza", r"mobi-?rio", r"cmtc", r"metro(?:rio)?", r"transportes? (?:publico|coletivo|complementar|por aplicativo|de passageiros)",
        r"sistema (?:de transporte|municipal de onibus|brt|vlt)", r"linhas? de onibus", r"servico publico de transporte", r"subsidio tarifario",
        r"remuneracao por quilometr\w+", r"onibus eletric\w+", r"stpl", r"ciclovias?", r"ciclofaixas?", r"bicicletas? compartilhad\w+",
        r"faixas? (?:exclusiva|seletiva)s?", r"corredor(?:es)? (?:expresso|exclusivo|de onibus|brt)", r"mobilidade urbana", r"plano de mobilidade",
        r"estacionamento rotativo", r"transbrasil", r"transoeste", r"transcarioca", r"transolimpica", r"teleferico", r"concessionarias? de onibus",
        r"consorcios? operacional\w*", r"servico de taxi", r"taxistas?", r"itinerari\w+", r"onibus municipa\w+",
        r"ordenamento (?:do )?(?:transporte|viario)", r"pontos? de (?:onibus|parada)", r"garage(?:m|ns) de onibus"),
        T(r"tarifas?", r"frota", r"onibus", r"vans", r"mobilidade", r"smtr", r"passageiros"),
        r"\b(transporte|onibus|passageir|viario|concessao|regulament|tarif|subsidio|linhas?)\b"),
    "aeroportos e aquaviario": (22, T(
        r"aeroportos?", r"aeroporto (?:santos dumont|internacional|do galeao|tom jobim)", r"riogaleao", r"aeroportuari\w+", r"infraero", r"anac",
        r"heliport\w+", r"transporte aquaviario", r"aquaviari\w+", r"hidroviari\w+", r"barcas", r"catamara\w*", r"estacao (?:de barcas|hidroviaria)",
        r"travessias? maritim\w+", r"antaq", r"atracadouros?"), None, None),
    "urbanismo": (18, T(
        r"requalificacao", r"revitalizacao", r"reurbanizacao", r"estruturacao urbana", r"operacao urbana(?: consorciada)?", r"zoneamento",
        r"uso e ocupacao do solo", r"parcelamento do solo", r"area de especial interesse \w+", r"aeiu", r"aeis", r"aeit", r"projeto de alinhamento",
        r"porto maravilha", r"cdurp", r"rio-?urbe", r"reviver centro", r"bairro maravilha", r"parque linear", r"mobiliario urbano",
        r"plano de estruturacao", r"licenciamento urbanistico", r"outorga onerosa", r"potencial construtivo", r"retrofit",
        r"habitacao de interesse social", r"iluminacao publica", r"rioluz", r"compur", r"politica urbana", r"plano diretor"),
        T(r"pracas?", r"parques?", r"calcadas?", r"passeios?", r"largos?", r"orla", r"mirantes?", r"espacos? publicos?", r"urbanizacao",
          r"arborizacao", r"pavimentacao"),
        r"\b(reforma|obras?|requalific|revitaliz|urbaniz|implantacao|construcao|projeto executivo|concessao|adocao|manutencao e conservacao|"
        r"recuperacao|intervenc|paisagis)\w*"),
    "desapropriacao": (26, T(
        r"desapropria\w+", r"hasta publica", r"imissao (?:na|de) posse", r"declara de utilidade"), T(r"utilidade publica", r"interesse social"),
        r"\b(imovel|imoveis|terreno|area)\b"),
    "patrimonio imobiliario e sedes": (24, T(
        r"alienacao de (?:imove\w+|bens imoveis|terrenos?|areas?)", r"venda de imove\w+", r"leilao de imove\w+", r"permuta",
        r"concessao de direito real de uso", r"cdru", r"direito de superficie", r"doacao de (?:imovel|area|terreno)", r"desafeta\w+",
        r"fundo (?:de investimento )?imobiliario", r"patrimonio imobiliario", r"imoveis (?:proprios )?(?:do municipio|municipais)",
        r"(?:nova|futura) sede (?:da prefeitura|administrativa|do (?:governo|poder executivo))", r"novo centro administrativo",
        r"(?:mudanca|transferencia) da sede", r"palacio da cidade", r"proprios municipais"),
        T(r"alienacao", r"leilao", r"cessao de uso", r"imove\w+ (?:do|de propriedade do) municipio"),
        r"\b(imove\w+|terrenos?|edificio|predio|lote)\b"),
    "credito e parcerias": (26, T(
        r"operac(?:ao|oes) de credito", r"garantia da uniao", r"contragarantias?", r"banco interamericano", r"banco mundial", r"bird",
        r"banco de desenvolvimento da america latina", r"novo banco de desenvolvimento", r"agencia francesa de desenvolvimento", r"jica", r"kfw",
        r"debentures?", r"securitizacao", r"cessao de creditos?", r"ppps?", r"parcerias? publico-? ?privadas?",
        r"concess(?:ao|oes) (?:comum|patrocinada|administrativa|de servico publico|onerosa|de uso de bem publico)", r"contrato de concessao",
        r"poder concedente", r"subconcess\w+", r"ccpar", r"procedimento de manifestacao de interesse", r"pmi", r"estudos de viabilidade"),
        T(r"emprestimos?", r"financiamentos?", r"bid", r"caf", r"bndes", r"ndb", r"afd", r"concessionari\w+", r"modelagem"),
        r"\b(credito|banco|captacao|concess|parceria|investimento|projeto)\w*"),
    "convenios e acordos": (20, T(
        r"termos? de execucao descentralizada", r"transferegov", r"protocolos? de intencoes", r"memorando de entendimento",
        r"cooperacao internacional", r"consorcio publico"),
        T(r"uniao federal", r"governo federal", r"ministerio d[aoe]s? [a-z]+", r"estado do rio de janeiro", r"governo do estado",
          r"secretaria de estado", r"agetransp", r"antt", r"aneel", r"anatel", r"agencias? reguladoras?", r"organismos? internaciona\w+",
          r"onu", r"unesco", r"pnud", r"onu-habitat", r"unicef", r"opas", r"c40", r"bloomberg", r"caixa economica federal", r"detran",
          r"inea", r"iphan", r"spu", r"secretaria do patrimonio da uniao", r"bndes", r"banco mundial", r"bid", r"caf", r"metro ?rio", r"supervia"),
        r"\b(convenio|acordo de cooperacao|acordo de parceria|termo de cooperacao|cooperacao tecnica|termo de adesao|acordo de resultados|"
        r"protocolo de intencoes|instrumento de cooperacao|repasse)\w*"),
    "ciencia, tecnologia e dados": (20, T(
        r"inteligencia artificial", r"aprendizado de maquina", r"machine learning", r"ciencia,? tecnologia(?: e inovacao)?", r"smcti",
        r"startups?", r"maravalley", r"dados abertos", r"protecao de dados(?: pessoais)?", r"lgpd", r"governanca de dados", r"data ?rio",
        r"escritorio de dados", r"governo digital", r"transformacao digital", r"computacao em nuvem", r"data ?centers?", r"datacenter",
        r"reconhecimento facial", r"ciberseguranca", r"seguranca cibernetica", r"chatbot", r"sandbox regulatorio", r"5g", r"cidade inteligente",
        r"internet (?:gratuita|publica|banda larga|das coisas)", r"wi-?fi (?:publico|gratuito)", r"fibra optica"),
        T(r"inovacao", r"tecnologia da informacao", r"iplanrio", r"plataformas? digita\w+", r"software", r"algoritm\w+", r"conectividade",
          r"biometri\w+", r"seguranca da informacao", r"nuvem"),
        r"\b(contrat|aquisic|implanta|desenvolviment|licitac|regulament|politica|programa|institui|plataforma)\w*"),
    "seguranca, civitas e operacoes": (20, T(
        r"forca municipal", r"forca de seguranca municipal", r"civitas", r"centro de operacoes(?: e resiliencia)?", r"cor(?:-| )rio",
        r"videomonitoramento", r"cercamento eletronico", r"leitura (?:automatica )?de placas", r"alerta rio", r"monitoramento (?:urbano|integrado)",
        r"porte de arma", r"armas? de fogo", r"armamento", r"municoes"),
        T(r"guarda municipal", r"gm-?rio", r"cameras?", r"resiliencia", r"defesa civil", r"seguranca publica", r"ordem publica", r"seop", r"sirenes"),
        r"\b(contrat|aquisic|implanta|regulament|institui|cria|estrutura|programa|convenio|cooperacao|licitac|plano)\w*"),
}

FORTES = T(r"contrato de concessao", r"concess(?:ao|oes) (?:comum|patrocinada|administrativa|de servico publico|onerosa)", r"poder concedente",
           r"ppps?", r"parceria publico-? ?privada", r"operac(?:ao|oes) de credito", r"desapropria\w+", r"hasta publica",
           r"alienacao de (?:imove\w+|bens imoveis|terrenos?)", r"leilao de imove\w+", r"garantia da uniao", r"banco mundial",
           r"banco interamericano", r"inteligencia artificial", r"civitas", r"forca municipal", r"bilhetagem", r"vlt", r"brt", r"sppo",
           r"jae", r"subsidio tarifario", r"aeroporto \w+", r"transporte aquaviario", r"barcas", r"(?:nova|futura) sede \w+",
           r"novo centro administrativo")

PESSOAL = re.compile(
    r"\b(nomear|exonerar|designar|dispensar|tornar sem efeito|aposentar|conceder (?:licenca|ferias|aposentadoria|abono|adicional|"
    r"gratificacao|pensao|afastamento|progressao|triênio|trienio)|ceder|cessao do servidor|lotar|remover|readaptar|reconduzir|reintegrar|"
    r"prorrogar a cessao|autorizar o afastamento|averbar|enquadrar|apostil\w+ (?:titulo|proventos)|licenca|ferias|aposentadoria|"
    r"pensao|abono de permanencia|readaptacao|progressao funcional|estagio probatorio|substituir eventualmente|responder pelo expediente|"
    r"vacancia|posse|empossar|contratacao temporaria|processo seletivo|candidatos? (?:aprovad|classificad|convocad))\b")
ALTO_ESCALAO = re.compile(
    r"\b(nomear|exonerar)\b[^;]{0,260}?\b(?:cargo|funcao|emprego)(?: em comissao| de confianca)?,? (?:de )?"
    r"(secretari[oa](?: municipal| especial|-chefe| executiv[oa])|subsecretari[oa]|presidente|diretor[a]?[- ]presidente|"
    r"procurador[a]?[- ]geral|controlador[a]?[- ]geral|chefe (?:de|do) gabinete do prefeito|comandante|inspetor[a]?[- ]geral|"
    r"coordenador[a]? (?:geral|executiv[oa])|chefe executiv[oa])")
ROTINA = re.compile(
    r"\b(interdi\w+ (?:parcial |total )?(?:de|da|do|das|dos|ao) (?:trafego|transito|via|rua|faixa)|para (?:a )?realizacao d[oe]s? evento|"
    r"autoriza (?:a )?(?:utilizacao|interdicao|circulacao) de vias|ponto facultativo|abre (?:ao orcamento|credito suplementar|creditos? suplementar)|"
    r"credito suplementar|remanejamento|horario de funcionamento d[ao] reparticao|notificac\w+ de (?:autuacao|penalidade)|auto de infracao|"
    r"recurso de multa|jari|defesa previa|isencao de iptu|restituicao|parcelamento de debito|certidao|habite-se|licenca de obras?|"
    r"aceitacao de obras?|ambulante|comercio ambulante|feira livre|termo de permissao de uso para (?:evento|realizacao)|"
    r"fiscal do contrato|gestor do contrato|comissao de fiscalizacao|designar (?:os )?servidores?|convocacao de reuniao|"
    r"relacao de candidatos|cumpra as exigencias|indefiro|arquive-se|intima\w+|notifica\w+ (?:o|a) (?:proprietario|responsavel)|"
    r"filmage\w+|grava\w+ (?:de|da|do)|producao de conteudo audiovisual|reserva de vagas de estacionamento|estagi\w+|"
    r"liquidacoes programadas|programacao de pagamento|prestacao de contas dos gestores|sistema descentralizado de pagamento|"
    r"faz saber aos contribuintes|isencao da taxa|taxa de coleta|remissao|esclarecimento|impugnacao ao edital|"
    r"sindicancia|processo administrativo disciplinar|inquerito administrativo|comite de enfrentamento)\b")
ROTINA_TITULO = re.compile(r"\b(interdi\w+|filmage\w+|reserva de vagas|evento|ponto facultativo|credito suplementar|estagi\w+|"
                           r"permissao de uso|autorizacao de uso|sindicancia|esclarecimento|liquidacoes programadas|"
                           r"programacao de pagamento|vale[- ]transporte|cumpra as exigencias|resultado dos recursos|"
                           r"permite o estacionamento|parada de veiculos|fechamento de via|a titulo precario)\b")
PESSOAL_FORTE = re.compile(r"\b(servidores contratados por prazo determinado|contratados? por prazo determinado|contratacao temporaria|"
                           r"processo seletivo simplificado|contrato de trabalho por tempo determinado|agente de apoio a educacao)\b")
EXPEDIENTE_DO = re.compile(r"^(prefeitura da cidade do rio de janeiro prefeito|aviso a imprensa da cidade|contrato que esteja em desacordo|"
                           r"preco das publicacoes|.{0,40}empresa municipal de artes graficas)")
ORCAMENTO = re.compile(r"abre credito (?:suplementar|especial|extraordinario)")
BANAL = re.compile(
    r"\b(material(?:is)? de (?:consumo|expediente|limpeza|escritorio|informatica|construcao)|generos alimenticios|alimenta\w+ escolar|"
    r"medicamentos?|insumos? (?:hospitalar|medic|odontolog|laborator)\w*|uniformes?|fardamentos?|toner|cartuchos?|papel|agua mineral|"
    r"combustive\w+|pneus?|mobiliario(?! urbano)|cadeiras|servicos? de limpeza|limpeza e conservacao|conservacao predial|manutencao predial|"
    r"ar[- ]condicionado|refrigeracao|vigilancia (?:patrimonial|armada|desarmada)|copeiragem|recepcao|portaria|locacao de veiculos|"
    r"fornecimento de refeicoes|coffee[- ]?break|buffet|grafica|impressao|dedetizacao|desratizacao|jardinagem|lavanderia|telefonia|"
    r"seguro de veiculos|passagens aereas|hospedagem|elevadores|extintores|gases medicinais|oxigenio|exames|laboratoriais|"
    r"enxoval|cama e banho|brinquedos|kits? escolar\w*|livros didaticos|instrumentos musicais|eventos? (?:culturais|esportivos)|"
    r"show|apresentacao artistica|artistas?|oficinas?|equipamentos? de protecao individual|epi|materia(?:l|is) de consumo|"
    r"materia(?:l|is) (?:hospitalar|laboratoria\w*|medico|odontologico)|reagentes|curativos|ortese|protese|alimentos?|"
    r"servicos? de saude|exames|leitos)\b")
INTERNACIONAL = T(r"bid", r"banco mundial", r"bird", r"caf", r"ndb", r"afd", r"jica", r"kfw", r"onu", r"unesco", r"pnud", r"unicef",
                  r"opas", r"oms", r"c40", r"organismo internacional", r"cooperacao internacional")

RX_VALOR = re.compile(r"R\$\s?([0-9][0-9.\s]*,\d{2})")
RX_PROC = re.compile(r"\b(\d{6}\.\d{6}/\d{4}-\d{2}|\d{2}/\d{2}/\d{3}\.\d{3}/\d{4}|\d{2}/\d{3}\.\d{3}/\d{4}|"
                     r"\d{2}/\d{6}/\d{4}|[A-Z]{2,5}-PRO-\d{4}/\d{4,6})")
RX_OBJETO = re.compile(r"(?:objeto\s*[:\-]|tendo (?:como|por) objeto|cujo objeto (?:[eé] )?|objetivando|visando (?:a|à) )\s*(.{15,600})", re.I)
RX_FIM_PREAMBULO = re.compile(
    r"\s(?:O|A) (?:PREFEITO|PREFEITA|SECRET[AÁ]RI[OA]|PRESIDENTE|DIRETOR|DIRETORA|SUBSECRET[AÁ]RI[OA]|COORDENADOR|COORDENADORA|"
    r"CHEFE|CONTROLADOR|PROCURADOR|COMANDANTE|SUPERINTENDENTE|GERENTE|COMISS[AÃ]O|CONSELHO|COMIT[EÊ])|\sRESOLVE|\sDECRETA|\sCONSIDERANDO")


def num_br(s):
    try:
        return float(re.sub(r"[\s.]", "", s).replace(",", "."))
    except ValueError:
        return None


def tipo_ato(t):
    u = t[:160].upper()
    if re.match(r"LEI (COMPLEMENTAR )?N", u):
        return "LEI", "normativo"
    if re.match(r"DECRETO", u):
        return ("DECRETO P", "pessoal") if re.match(r"DECRETO RIO [\"“]P", u) else ("DECRETO", "normativo")
    for rx, nome in ((r"RESOLU[CÇ][AÃ]O", "RESOLUCAO"), (r"PORTARIA", "PORTARIA"), (r"INSTRU[CÇ][AÃ]O NORMATIVA", "INSTRUCAO NORMATIVA"),
                     (r"DELIBERA[CÇ][AÃ]O", "DELIBERACAO"), (r"ATO NORMATIVO", "ATO NORMATIVO")):
        if re.match(rx, u):
            if re.match(rx + r"[^\n]{0,25}?[\"“]P[\"”]", u):
                return nome + " P", "pessoal"
            return nome, "normativo"
    if re.match(r"(AVISO D[EA] (LICITA|PREG|CONCORR|LEIL|CHAMAMENTO|DISPENSA|CONSULTA|AUDI)|EDITAL|CHAMAMENTO|PREG[AÃ]O|CONCORR|LEIL[AÃ]O|"
                r"CREDENCIAMENTO|MANIFESTA|PROCEDIMENTO DE MANIFESTA|CONSULTA P|AUDI[EÊ]NCIA P|LICITA)", u):
        return "LICITACAO", "licitacao"
    if re.match(r"(HOMOLOGA|RESULTADO|ADJUDICA|ANULA|REVOGA[CÇ][AÃ]O D[AE] LICITA|AVISO DE (?:HOMOLOG|RESULT|ADJUD|REVOG|ANUL|JULG))", u):
        return "RESULTADO LICITACAO", "licitacao"
    if re.match(r"(EXTRATO|TERMO|CONTRATO|CONV[EÊ]NIO|ACORDO|ATA DE REGISTRO|APOSTILA|ORDEM DE SERVI|DISPENSA|INEXIGIBILIDADE)", u):
        n = nz(t[:900])
        if re.search(r"convenio|acordo de cooperacao|termo de cooperacao|protocolo de intencoes|termo de execucao descentralizada|"
                     r"memorando de entendimento|termo de colaboracao|termo de fomento", n):
            return "CONVENIO/ACORDO", "acordo"
        if re.search(r"aditivo|apostila|prorroga|reequilibrio|reajuste", n):
            return "ADITIVO", "contrato"
        return "CONTRATO", "contrato"
    if re.match(r"(DESPACHO|EXPEDIENTE|PROCESSO|ATO D)", u):
        return "DESPACHO", "outro"
    return "OUTRO", "outro"


def ementa(t):
    tit = re.match(r"(.{0,140}?\b(?:DE|EM) \d{1,2}[º°]? DE [A-ZÇ]+ DE \d{4})", t)
    if not tit:
        return t[:140], ""
    resto = t[tit.end():]
    m = RX_FIM_PREAMBULO.search(resto)
    em = resto[:m.start()] if m and m.start() > 10 else resto[:500]
    return tit.group(1), em.strip(" .:-")[:700]


def classificar(a):
    t = a["texto"]
    n = nz(t)
    a["tipo"], a["classe"] = tipo_ato(t)
    if a["classe"] in ("normativo", "pessoal") and not norma_real(t):
        a["tipo"], a["classe"] = "CITACAO", "outro"
    au = re.search(r"Autor(?:a|es|as)?\s*:\s*([^.]{3,200})", t[:2500])
    a["autor"] = au.group(1).strip() if au and a["tipo"] == "LEI" else None
    a["titulo"], a["ementa"] = ementa(t)
    valores = [v for v in (num_br(x) for x in RX_VALOR.findall(t)) if v]
    a["valor"] = max(valores) if valores else None
    mp = RX_PROC.search(t)
    a["processo"] = mp.group(1) if mp else None
    mo = RX_OBJETO.search(t)
    a["objeto"] = re.sub(r"\s+", " ", mo.group(1)).strip()[:500] if mo else None
    a["temas"], pts = {}, []
    for nome, (peso, rx, fraco, ctx) in TEMAS.items():
        termos = set(m.group(0) for m in rx.finditer(n))
        if fraco is not None and (termos or re.search(ctx, n)):
            termos |= set(m.group(0) for m in fraco.finditer(n))
        termos = sorted(termos)
        if termos and (rx.search(n) or len(termos) >= 2 or a["classe"] in ("normativo", "licitacao", "acordo")):
            a["temas"][nome] = termos
            pts.append(peso + min(len(termos) - 1, 3) * 3)
    pts.sort(reverse=True)
    score = sum(pts[:2]) + 4 * len(pts[2:])
    flags = []
    fortes = sorted(set(m.group(0) for m in FORTES.finditer(n)))
    if fortes:
        score += 14
        flags.append("FORTE:" + ",".join(fortes[:6]))
    if INTERNACIONAL.search(n):
        flags.append("INTERNACIONAL")
    v = a["valor"] or 0
    score += 30 if v >= 1e8 else 24 if v >= 2e7 else 16 if v >= 5e6 else 8 if v >= 1e6 else 0
    if re.match(r"(audiencia|consulta) publica", n):
        score += 12
    if a["classe"] == "normativo":
        score += 12 if a["tipo"] in ("LEI", "DECRETO") else 6
    corpo = n[n.find("resolve"):][:500] if "resolve" in n[:1500] else n[:700]
    if a["classe"] == "pessoal" or PESSOAL_FORTE.search(n[:1500]) or (PESSOAL.search(corpo) and not fortes and v < 1e6):
        flags.append("PESSOAL")
        if ALTO_ESCALAO.search(n[:3000]):
            flags.append("ALTO_ESCALAO")
    if EXPEDIENTE_DO.match(n):
        flags.append("ROTINA")
    elif ORCAMENTO.search(n[:400]):
        flags.append("ORCAMENTO")
    elif ROTINA_TITULO.search(nz(a["titulo"] + " " + a["ementa"])[:500]) or (
            a["classe"] != "normativo" and ROTINA.search(n[:2500]) and not fortes and v < 5e6):
        flags.append("ROTINA")
    alvo_banal = nz(a["objeto"] or t[:900])
    if a["classe"] in ("licitacao", "contrato", "outro") and BANAL.search(alvo_banal) and not fortes and v < 2e7:
        flags.append("BANAL")
    if a["classe"] in ("licitacao", "contrato", "acordo", "outro") and a["valor"] is not None and v < 5e5 and not fortes:
        flags.append("VALOR_BAIXO")
    a["score"], a["flags"] = score, flags
    return a


def elegivel(a):
    f = a["flags"]
    if "PESSOAL" in f:
        return False
    if "ORCAMENTO" in f:
        return False  # créditos suplementares saem agrupados na seção C2
    if a["tipo"] in ("LEI", "DECRETO"):
        return True  # índice de leis e decretos sai inteiro; a triagem final é do modelo
    if not a["temas"]:
        return False
    if any(x in f for x in ("ROTINA", "BANAL", "VALOR_BAIXO")):
        return False
    return a["score"] >= 30


def fora_tema_alto(a):
    return (not a["temas"] and a["classe"] in ("licitacao", "contrato", "acordo") and (a["valor"] or 0) >= 1e8
            and "PESSOAL" not in a["flags"])


# ---------------------------------------------------------------- grifo de PEDRO DUARTE
def caixas_pd(page, nome=("PEDRO", "DUARTE")):
    W = page.get_text("words")
    out = []
    for i, w in enumerate(W):
        if nz(w[4]).strip(".,;:()").upper() != nome[0]:
            continue
        n1 = nz(W[i + 1][4]).upper() if i + 1 < len(W) else ""
        n2 = nz(W[i + 2][4]).upper() if i + 2 < len(W) else ""
        if n1.startswith(nome[1]):
            out += [w, W[i + 1]]
        elif n1.endswith("-") and (n1[:-1] + n2).startswith(nome[1]):
            out += [w, W[i + 1], W[i + 2]]
    return [fitz.Rect(w[:4]) for w in out]


def grifar(page):
    rs = caixas_pd(page, tuple(os.environ.get("DOM_GRIFO_NOME", "PEDRO DUARTE").upper().split()[:2]))
    for r in rs:
        an = page.add_highlight_annot(r)
        an.set_colors(stroke=(1, 0.9, 0))
        an.set_opacity(0.55)
        an.update()
    return len(rs)


def modo_png(pdf, pag, out):
    doc = fitz.open(pdf)
    p = doc[int(pag) - 1]
    n = grifar(p)
    p.get_pixmap(dpi=150, annots=True).save(out)
    print(f"GRIFO_OK {out} grifos={n} palavras")


def modo_pdf(pdf, p0, p1, out):
    src = fitz.open(pdf)
    doc = fitz.open()
    doc.insert_pdf(src, from_page=int(p0) - 1, to_page=int(p1) - 1)
    n = sum(grifar(p) for p in doc)
    doc.save(out, garbage=4, deflate=True)
    print(f"GRIFO_OK {out} grifos={n} palavras paginas={doc.page_count}")


# ---------------------------------------------------------------- execução diária
def brl(v):
    if v is None:
        return "sem valor"
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + s


def imprimir(a, limite=900):
    temas = "; ".join(f"{k}({', '.join(v[:5])})" for k, v in a["temas"].items()) or "nenhum"
    pags = f"{a['pagina']}" if a["pag_fim"] == a["pagina"] else f"{a['pagina']}-{a['pag_fim']}"
    print(f"\n[ed {a['edicao']} pag {pags} | {a['tipo']} | score {a['score']} | {a['orgao'] or '?'}{' / ' + a['unidade'] if a['unidade'] else ''}]")
    print(f"TEMAS: {temas} | FLAGS: {','.join(a['flags']) or 'nenhum'}")
    print(f"TITULO: {a['titulo']}")
    if a["ementa"]:
        print(f"EMENTA: {a['ementa']}")
    if a.get("autor"):
        print(f"AUTOR: {a['autor']}")
    if a["objeto"]:
        print(f"OBJETO: {a['objeto']}")
    print(f"VALOR: {brl(a['valor'])} | PROCESSO: {a['processo'] or '?'}")
    print(f"TRECHO: {a['texto'][:limite]}")


def run(alvo, work):
    os.makedirs(work, exist_ok=True)
    y, m, d = alvo.split("-")
    br = f"{d}/{m}/{y}"
    cache = os.path.join(work, "ultimas_edicoes.json")
    if os.path.exists(cache) and time.time() - os.path.getmtime(cache) < 600:
        lista = json.load(open(cache))
    else:
        lista = json.loads(http(API_EDICOES, timeout=60))["itens"]
        json.dump(lista, open(cache, "w"))
    principais = [e for e in lista if int(e.get("suplemento") or 0) == 0]
    ult = principais[0] if principais else lista[0]
    print(f"ULTIMA_EDICAO={ult['numero']} DATA={ult['data']} ALVO={br}")
    do_dia = [e for e in lista if e["data"] == br]
    if not any(int(e.get("suplemento") or 0) == 0 for e in do_dia):
        print("STATUS=NAO_PUBLICADO")
        return
    print("STATUS=PUBLICADO")
    dt = datetime.date(int(y), int(m), int(d))
    if dt.weekday() == 0:  # segunda: inclui edições de sábado e domingo, que saem de vez em quando
        for k in (2, 1):
            fds = (dt - datetime.timedelta(days=k)).strftime("%d/%m/%Y")
            extra = [e for e in lista if e["data"] == fds]
            if extra:
                print(f"EDICAO_FIM_DE_SEMANA data={fds} incluida")
                do_dia = extra + do_dia
    todos, eds = [], []
    for e in do_dia:
        sup = int(e.get("suplemento") or 0)
        nome = e.get("suplemento_nome") or ""
        if sup and any(x in nz(nome) for x in SUPLEMENTOS_IGNORADOS):
            print(f"SUPLEMENTO_IGNORADO id={e['id']} nome={nome}")
            continue
        pdf = os.path.join(work, f"dom_{e['id']}.pdf")
        try:
            if not os.path.exists(pdf) or os.path.getsize(pdf) < 5000:
                open(pdf, "wb").write(http(API_DOWNLOAD.format(e["id"]), binario=True, timeout=600))
        except Exception as ex:  # noqa: BLE001
            print(f"ERRO_DOWNLOAD id={e['id']} {'suplemento ' + nome if sup else 'edicao principal'}: {ex}")
            if not sup:
                sys.exit(1)
            continue
        atos, paginas, npag = extrair(pdf)
        rot = f"Suplemento {nome}" if sup else "Edicao principal"
        print(f"EDICAO id={e['id']} numero={e['numero']} data={e['data']} {rot} paginas={npag} atos={len(atos)} PDF={pdf}")
        print(f"LINK={API_DOWNLOAD.format(e['id'])}")
        with open(os.path.join(work, f"dom_{e['id']}.txt"), "w") as f:
            for i, t in enumerate(paginas, 1):
                f.write(f"\n\n##### PAGINA {i} #####\n{t}")
        for a in atos:
            a["edicao"] = e["id"]
            a["suplemento"] = rot if sup else ""
        todos += [classificar(a) for a in atos]
        eds.append((e, paginas))
        if sum(len(p) for p in paginas) < 5000:
            print("ALERTA texto quase vazio: PDF pode ser imagem; verificar com a ferramenta Read")
    json.dump(todos, open(os.path.join(work, "atos.json"), "w"), ensure_ascii=False, indent=1)

    print("\n=== A. PEDRO DUARTE ===")
    achou = 0
    for e, paginas in eds:
        for i, t in enumerate(paginas, 1):
            for mm in re.finditer(r"pedro\s+duar-?\s*te", nz(t)):
                achou += 1
                print(f"\n[edicao {e['id']} pag {i}] ...{t[max(0, mm.start() - 600):mm.end() + 400]}...")
    print(f"TOTAL_MENCOES_PEDRO_DUARTE={achou}")

    sec = [("B. LEIS", lambda a: a["tipo"] == "LEI"),
           ("C. DECRETOS (todos os nao pessoais; SEM_TEMA e ROTINA so entram se a ementa for de interesse)", lambda a: a["tipo"] == "DECRETO"),
           ("D. RESOLUCOES, PORTARIAS E OUTRAS NORMAS NOS TEMAS", lambda a: a["classe"] == "normativo" and a["tipo"] not in ("LEI", "DECRETO")),
           ("E. LICITACOES (avisos, editais, chamamentos, PMI, resultados) NOS TEMAS", lambda a: a["classe"] == "licitacao"),
           ("F. CONVENIOS, ACORDOS E COOPERACOES NOS TEMAS", lambda a: a["classe"] == "acordo"),
           ("G. CONTRATOS E ADITIVOS NOS TEMAS", lambda a: a["classe"] == "contrato"),
           ("H. OUTROS ATOS NOS TEMAS (despachos, expedientes)", lambda a: a["classe"] == "outro")]
    for titulo, filtro in sec:
        L = sorted([a for a in todos if filtro(a) and elegivel(a)], key=lambda a: -a["score"])
        print(f"\n=== {titulo} === ({len(L)})")
        for a in L[:40]:
            imprimir(a, 1400 if a["classe"] == "normativo" else 900)
        if len(L) > 40:
            print(f"(+{len(L) - 40} itens de score menor omitidos; ver atos.json)")

    cr = [a for a in todos if "ORCAMENTO" in a["flags"]]
    print(f"\n=== C2. CREDITOS SUPLEMENTARES E ESPECIAIS (agrupar numa linha) === ({len(cr)})")
    tot = 0
    for a in cr:
        mv = RX_VALOR.search(a["ementa"] or a["texto"][:600])
        v = num_br(mv.group(1)) if mv else None
        tot += v or 0
        fav = re.search(r"em favor d[aoe]s? (.{3,200}?)(?:\.|$| O PREFEITO)", a["texto"][:900])
        print(f"- [ed {a['edicao']} pag {a['pagina']}] {a['titulo']} | {brl(v)} | em favor de: {fav.group(1) if fav else '?'}")
    if cr:
        print(f"TOTAL_CREDITOS={brl(tot)}")

    print("\n=== I. FORA DOS TEMAS, VALOR A PARTIR DE R$ 100 MILHOES ===")
    for a in sorted([a for a in todos if fora_tema_alto(a)], key=lambda a: -(a["valor"] or 0))[:8]:
        imprimir(a, 500)

    print("\n=== J. ALTO ESCALAO (nomeacoes e exoneracoes de secretarios, subsecretarios, presidentes) ===")
    for a in [a for a in todos if "ALTO_ESCALAO" in a["flags"]]:
        print(f"[ed {a['edicao']} pag {a['pagina']}] {a['titulo']} | {a['texto'][:420]}")

    c = {}
    for a in todos:
        if not elegivel(a):
            k = ("PESSOAL" if "PESSOAL" in a["flags"] else "ROTINA" if "ROTINA" in a["flags"] else
                 "BANAL" if "BANAL" in a["flags"] else "VALOR_BAIXO" if "VALOR_BAIXO" in a["flags"] else
                 "SEM_TEMA" if not a["temas"] else "SCORE_BAIXO")
            c[k] = c.get(k, 0) + 1
    print(f"\nDESCARTADOS: {c} | TOTAL_ATOS={len(todos)}")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("run", "png", "pdf"):
        sys.exit(__doc__)
    if sys.argv[1] == "png":
        modo_png(*sys.argv[2:5])
    elif sys.argv[1] == "pdf":
        modo_pdf(*sys.argv[2:6])
    else:
        alvo = sys.argv[2] if len(sys.argv) > 2 else datetime.date.today().isoformat()
        run(alvo, sys.argv[3] if len(sys.argv) > 3 else os.path.expanduser("~/dom/run"))
