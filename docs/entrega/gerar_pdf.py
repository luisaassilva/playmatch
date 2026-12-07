# -*- coding: utf-8 -*-
"""
Gera o PDF da entrega final do PlayMatch.

Como usar:
  1. Preencha o bloco CONFIG abaixo com os dados reais (URL, métricas, resultados).
  2. Rode:  python gerar_pdf.py
  3. O PDF sai em Entrega_Final_PlayMatch.pdf, na mesma pasta.

Tudo que estiver como None aparece no PDF destacado em amarelo como [PREENCHER ...]
e é listado no terminal ao final, para nada ficar esquecido.
"""
import os
import re
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_LEFT
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer,
                                Table, TableStyle, KeepTogether, PageBreak)
from reportlab.graphics.shapes import Drawing, Rect, String, Line, Polygon, PolyLine
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping

# ============================================================================
# CONFIG — preencha com os dados reais da versão publicada
# ============================================================================
CONFIG = {
    # ---- Acesso ----
    "url_pagina": "https://luisaassilva.github.io/playmatch/",
    # Troque pela URL do Render quando a API for publicada (ex.: "https://playmatch-api.onrender.com")
    "url_api": "Pendente: API ainda não publicada no Render (a página funciona em modo demonstração)",
    "url_repo": "https://github.com/luisaassilva/playmatch",

    # ---- Versão do modelo em produção ----
    "versao_modelo": "v2026.12.07-0221 (demonstração, base sintética)",
    "data_versao": "06/12/2026",
    "modelo_em_producao": "Híbrido (item-item com PMI + TF-IDF), escolhido na validação, treinado na base sintética",
    "limiar_horas": "pendente para a base real; na base sintética, a busca em grade escolheu mais de 5 h",
    "faixas_confianca": "alta: 100 ou mais jogadores em comum; média: de 20 a 99; baixa: menos de 20, "
                        "ou recomendação feita só por conteúdo",

    # ---- Volume de dados usado no treino ----
    "n_usuarios": "pendente (base real); demonstração: 3.000 usuários sintéticos",
    "n_jogos": "pendente (base real); demonstração: 235 jogos fictícios",
    "n_interacoes": "pendente (base real); demonstração: 32.171 após a limpeza",
    "pct_kaggle": "pendente",
    "pct_api": "pendente (importação do Kaggle e coleta ainda não executadas)",
    "pct_removidos": "pendente (base real); demonstração: 7,96%",

    # ---- Métricas no conjunto de teste (strings, ex.: "0,083") ----
    # Ordem das colunas: Precision@10, Recall@10, nDCG@10, Cobertura, Novidade
    "titulo_metricas": "Resultados no conjunto de teste da <b>base sintética</b> (versão v2026.12.07-0221). "
                       "Servem para demonstrar o pipeline e o gate; não representam o desempenho com dados reais:",
    "metricas": {
        "Baseline: popularidade": ["0,032", "0,136", "0,086", "0,060", "3,54"],
        "Baseline: similaridade por tags": ["0,018", "0,074", "0,045", "1,000", "5,21"],
        "Item-item (PMI)": ["0,078", "0,338", "0,220", "0,919", "4,64"],
        "ALS (implicit)": ["0,048", "0,198", "0,123", "0,970", "4,99"],
        "Híbrido item-item + TF-IDF (em uso)": ["0,077", "0,327", "0,213", "0,923", "4,64"],
        "Híbrido ALS + TF-IDF": ["0,047", "0,196", "0,120", "0,970", "5,00"],
    },
    "ic_ndcg_producao": "[0,198; 0,229] na base sintética (800 usuários de teste, 1.000 reamostragens). "
                        "Gate: aprovado. As métricas com o dataset do Kaggle estão pendentes",

    # ---- Testes de desempenho e usabilidade ----
    "p95_ms": "pendente (API não publicada)",
    "taxa_erro": "pendente (API não publicada)",
    "partida_frio_s": "pendente (API não publicada)",
    "lighthouse": "pendente (não executado)",
    "n_participantes": "pendente (sessões não realizadas)",
    "sus_medio": "pendente",
    "sucesso_tarefas": "pendente",
    "compreensao": "pendente",
    "pct_uteis": "pendente",

    # ---- Escopo ----
    "simplificacoes": (
        "Na data da entrega, a API (Render) e o banco de feedback (Supabase) ainda não foram publicados, e o modelo "
        "no ar foi treinado com uma <b>base sintética</b> (jogos e jogadores fictícios). A importação do dataset do "
        "Kaggle e a coleta pela Steam Web API dependem de credenciais ainda não configuradas. Por isso a página "
        "funciona em <b>modo demonstração</b>: calcula as recomendações no navegador a partir dos artefatos "
        "publicados (a mesma lógica da API) e não registra votos. O código de todo o pipeline (coleta "
        "anonimizada, limpeza, item-item, ALS, TF-IDF, híbrido, avaliação, gate e registro de versões), a API e "
        "os workflows estão prontos no repositório."),

    # ---- Texto extra da seção de testes e da seção de acesso ----
    "nota_testes": (
        "O repositório tem 36 testes automatizados (pytest), executados pela CI do GitHub Actions a cada push. "
        "Em 06/12/2026 todos passaram. Eles cobrem limpeza, matriz, PMI conferido à mão, divisão sem vazamento, "
        "métricas, partida a frio, híbrido, explicações, filtros, faixas de confiança, gate, registro e "
        "restauração de versões, API e coleta com a Steam Web API simulada. Os testes de modelo rodaram na base "
        "sintética; os de carga (Locust), interface (Playwright), Lighthouse, golden set e usabilidade com "
        "usuários ainda não foram executados."),
    "nota_acesso": (
        "<b>Modo demonstração (situação em 06/12/2026):</b> como a API ainda não está publicada, a página calcula "
        "as recomendações no próprio navegador, com o modelo treinado na base sintética. Os nomes dos jogos são "
        "fictícios, e os votos útil / não útil não são registrados. Quando a API estiver no ar, a página passa a "
        "usá-la automaticamente."),

    # ---- Resultado de cada caso de teste ----
    # Valores aceitos: "Aprovado", "Reprovado", "Parcial", "Não executado"
    "resultados": {
        "TM01": "Aprovado", "TM02": "Aprovado", "TM03": "Aprovado", "TM04": "Aprovado", "TM05": "Parcial",
        "TM06": "Parcial", "TM07": "Parcial", "TM08": "Parcial", "TM09": "Parcial", "TM10": "Parcial",
        "TM11": "Não executado", "TM12": "Aprovado", "TM13": "Não executado", "TM14": "Não executado",
        "TM15": "Parcial", "TM16": "Aprovado", "TM17": "Aprovado", "TM18": "Aprovado", "TM19": "Parcial",
        "TM20": "Não executado",
        "TI01": "Aprovado", "TI02": "Parcial", "TI03": "Aprovado", "TI04": "Aprovado", "TI05": "Aprovado",
        "TI06": "Aprovado", "TI07": "Aprovado", "TI08": "Aprovado", "TI09": "Aprovado", "TI10": "Não executado",
        "TI11": "Não executado", "TI12": "Aprovado", "TI13": "Parcial", "TI14": "Aprovado", "TI15": "Aprovado",
        "TI16": "Parcial", "TI17": "Aprovado", "TI18": "Aprovado", "TI19": "Parcial", "TI20": "Não executado",
        "TI21": "Parcial", "TI22": "Aprovado", "TI23": "Aprovado", "TI24": "Aprovado", "TI25": "Aprovado",
        "TI26": "Aprovado", "TI27": "Não executado", "TI28": "Parcial", "TI29": "Parcial", "TI30": "Aprovado",
        "TI31": "Não executado", "TI32": "Não executado",
        **{f"TU{i:02d}": "Não executado" for i in range(1, 23)},
    },
    "observacoes": {
        "TM01": "relatório de remoção por motivo gerado no treino",
        "TM03": "teste automatizado; mesma partição com a mesma semente",
        "TM04": "verificado no código (train.py): busca em grade só na validação",
        "TM05": "base sintética; nDCG conferido à mão",
        "TM06": "base sintética: híbrido 0,213 contra 0,086 e 0,045",
        "TM07": "gate testado; sem versão real anterior",
        "TM08": "base sintética",
        "TM09": "reduz jogos populares no top-10; demais critérios não medidos",
        "TM10": "conteúdo e baixa confiança ok; nDCG do segmento não medido",
        "TM15": "partição reproduzível; treino completo não reexecutado",
        "TM16": "100 pares recalculados (base sintética)",
        "TM19": "CPU, base sintética; tempo com a base real não medido",
        "TI02": "combinação conferida à mão com 2 jogos",
        "TI12": "chamadas externas bloqueadas no teste",
        "TI13": "treino → gate → publicação; coleta testada à parte",
        "TI16": "troca durante consultas não testada",
        "TI19": "artefato ausente; corrompido não testado",
        "TI21": "workflows configurados, ainda não disparados",
        "TI23": "Steam Web API simulada (mock)",
        "TI24": "mock",
        "TI25": "mock; salt fora do repositório",
        "TI28": "dependências revisadas; bloqueio de rede só na API",
        "TI29": "página no GitHub Pages; API pendente",
        "TU01": "página publicada; teste formal pendente",
    },
}

# ============================================================================
# Estilo
# ============================================================================
AQUI = os.path.dirname(os.path.abspath(__file__))
SAIDA = os.path.join(AQUI, "Entrega_Final_PlayMatch.pdf")

FONTES = r"C:\Windows\Fonts"
pdfmetrics.registerFont(TTFont("Arial", os.path.join(FONTES, "arial.ttf")))
pdfmetrics.registerFont(TTFont("Arial-Bold", os.path.join(FONTES, "arialbd.ttf")))
pdfmetrics.registerFont(TTFont("Arial-Italic", os.path.join(FONTES, "ariali.ttf")))
pdfmetrics.registerFont(TTFont("Arial-BoldItalic", os.path.join(FONTES, "arialbi.ttf")))
addMapping("Arial", 0, 0, "Arial")
addMapping("Arial", 1, 0, "Arial-Bold")
addMapping("Arial", 0, 1, "Arial-Italic")
addMapping("Arial", 1, 1, "Arial-BoldItalic")

AZUL = colors.HexColor("#2E4A7D")
AZUL_CLARO = colors.HexColor("#EEF2F8")
VERDE = colors.HexColor("#2E7D52")
VERDE_CLARO = colors.HexColor("#E8F3EC")
LARANJA = colors.HexColor("#C0661A")
CINZA = colors.HexColor("#5F6673")
BORDA = colors.HexColor("#C9D1DE")
ZEBRA = colors.HexColor("#F5F7FB")

base = dict(fontName="Arial", fontSize=9.6, leading=13.4, textColor=colors.HexColor("#1F2328"))
S = {
    "titulo": ParagraphStyle("titulo", fontName="Arial-Bold", fontSize=26, leading=30, textColor=AZUL),
    "subtitulo": ParagraphStyle("subtitulo", fontName="Arial", fontSize=12.5, leading=16, textColor=CINZA),
    "h1": ParagraphStyle("h1", fontName="Arial-Bold", fontSize=14.5, leading=18, textColor=AZUL,
                         spaceBefore=14, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="Arial-Bold", fontSize=11, leading=14, textColor=colors.HexColor("#1F2328"),
                         spaceBefore=9, spaceAfter=3),
    "corpo": ParagraphStyle("corpo", alignment=TA_JUSTIFY, spaceAfter=5, **base),
    "bullet": ParagraphStyle("bullet", leftIndent=12, bulletIndent=2, spaceAfter=2.5, **base),
    "num": ParagraphStyle("num", leftIndent=16, bulletIndent=2, spaceAfter=3, **base),
    "cel": ParagraphStyle("cel", fontName="Arial", fontSize=8.2, leading=10.6),
    "celb": ParagraphStyle("celb", fontName="Arial-Bold", fontSize=8.2, leading=10.6),
    "celh": ParagraphStyle("celh", fontName="Arial-Bold", fontSize=8.2, leading=10.6, textColor=colors.white),
    "legenda": ParagraphStyle("legenda", fontName="Arial-Italic", fontSize=8.2, leading=11, textColor=CINZA,
                              spaceBefore=3, spaceAfter=8),
    "figtit": ParagraphStyle("figtit", fontName="Arial-Bold", fontSize=9.5, leading=12, textColor=AZUL,
                             alignment=TA_CENTER, spaceAfter=4),
    "caixa": ParagraphStyle("caixa", fontName="Arial", fontSize=9.6, leading=13.6),
    "formula": ParagraphStyle("formula", fontName="Arial", fontSize=9.6, leading=13.4, alignment=TA_CENTER,
                              spaceBefore=2, spaceAfter=6),
}

PENDENTES = []


def ph(rotulo, curto=False):
    """Marcador de campo a preencher (destacado em amarelo)."""
    PENDENTES.append(rotulo)
    if curto:
        return '<font backColor="#FFE97A">[PREENCHER]</font>'
    return f'<font backColor="#FFE97A">[PREENCHER: {rotulo}]</font>'


def v(chave, rotulo=None):
    val = CONFIG.get(chave)
    return val if val not in (None, "") else ph(rotulo or chave)


def link(chave, rotulo):
    val = CONFIG.get(chave)
    if not val:
        return ph(rotulo)
    if not str(val).startswith("http"):
        return val
    return f'<link href="{val}" color="#2E4A7D"><u>{val}</u></link>'


_PRINC = re.compile(r"\[((?:Privacidade|Equidade|Explicabilidade|Transparência|Robustez)[^\]]*)\]")


def marca(texto):
    """Destaca as referências aos princípios éticos, ex.: [Privacidade]."""
    return _PRINC.sub(r'<font color="#2E4A7D"><i>[\1]</i></font>', texto)


def p(texto, estilo="corpo"):
    return Paragraph(marca(texto), S[estilo])


def bullets(itens, estilo="bullet"):
    return [Paragraph(marca(t), S[estilo], bulletText="•") for t in itens]


def numerados(itens):
    return [Paragraph(t, S["num"], bulletText=f"{i}.") for i, t in enumerate(itens, 1)]


def tabela(linhas, larguras, cab=True, negrito_col0=False, estilo_extra=None):
    dados = []
    for i, linha in enumerate(linhas):
        nova = []
        for j, c in enumerate(linha):
            if isinstance(c, str):
                if i == 0 and cab:
                    st = S["celh"]
                elif j == 0 and negrito_col0:
                    st = S["celb"]
                else:
                    st = S["cel"]
                nova.append(Paragraph(marca(c), st))
            else:
                nova.append(c)
        dados.append(nova)
    t = Table(dados, colWidths=[w * mm for w in larguras], repeatRows=1 if cab else 0)
    est = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, BORDA),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDA),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
        ("LEFTPADDING", (0, 0), (-1, -1), 4.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4.5),
    ]
    if cab:
        est.append(("BACKGROUND", (0, 0), (-1, 0), AZUL))
        for r in range(2, len(dados), 2):
            est.append(("BACKGROUND", (0, r), (-1, r), ZEBRA))
    if estilo_extra:
        est.extend(estilo_extra)
    t.setStyle(TableStyle(est))
    return t


def caixa(texto, fundo=AZUL_CLARO, borda=AZUL):
    t = Table([[Paragraph(texto, S["caixa"])]], colWidths=[170 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), fundo),
        ("LINEBEFORE", (0, 0), (0, -1), 3, borda),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


# ============================================================================
# Figura da arquitetura
# ============================================================================
def seta(d, x1, y1, x2, y2, cor, larg=1.1):
    d.add(Line(x1, y1, x2, y2, strokeColor=cor, strokeWidth=larg))
    import math
    ang = math.atan2(y2 - y1, x2 - x1)
    t = 5.5
    pts = [x2, y2,
           x2 - t * math.cos(ang - 0.42), y2 - t * math.sin(ang - 0.42),
           x2 - t * math.cos(ang + 0.42), y2 - t * math.sin(ang + 0.42)]
    d.add(Polygon(pts, fillColor=cor, strokeColor=cor, strokeWidth=0.5))


def caixa_etapa(d, x, y, w, h, num, titulo, sub, cor):
    d.add(Rect(x, y, w, h, rx=6, ry=6, fillColor=colors.white, strokeColor=cor, strokeWidth=1.1))
    d.add(Rect(x + 5, y + h - 14, 12, 10, rx=1.5, ry=1.5, fillColor=cor, strokeColor=cor))
    d.add(String(x + 11, y + h - 11.5, str(num), fontName="Arial-Bold", fontSize=7, fillColor=colors.white,
                 textAnchor="middle"))
    yy = y + h - 25
    for linha in titulo:
        d.add(String(x + w / 2, yy, linha, fontName="Arial-Bold", fontSize=7.4, textAnchor="middle"))
        yy -= 8.8
    for linha in sub:
        d.add(String(x + w / 2, yy, linha, fontName="Arial", fontSize=6.5, fillColor=CINZA, textAnchor="middle"))
        yy -= 7.8


def figura_arquitetura():
    W, H = 170 * mm, 99 * mm
    d = Drawing(W, H)
    loop_x = W - 5
    area = W - 14
    g = 9
    bw = (area - 2 * 6 - 4 * g) / 5
    bh = 60

    # Faixas
    top_y0, top_h = H - 96, 96
    bot_y0, bot_h = 24, 98
    d.add(Rect(0, top_y0, area, top_h, fillColor=AZUL_CLARO, strokeColor=None))
    d.add(Rect(0, bot_y0, area, bot_h, fillColor=VERDE_CLARO, strokeColor=None))
    d.add(String(7, H - 11, "PIPELINE OFFLINE (GitHub Actions — coleta diária / retreino semanal)",
                 fontName="Arial-Bold", fontSize=7.2, fillColor=AZUL))
    d.add(String(7, bot_y0 + bot_h - 11, "SERVIÇO ONLINE (página web pública + API)",
                 fontName="Arial-Bold", fontSize=7.2, fillColor=VERDE))

    topo = [
        (1, ["Fontes de dados"], ["Kaggle CC0 +", "Steam Web API"]),
        (2, ["Coleta e", "anonimização"], ["hash + salt"]),
        (3, ["Limpeza e matriz"], ["usuário × jogo", "log(1 + horas)"]),
        (4, ["Treino dos", "modelos"], ["item-item, ALS,", "TF-IDF, híbrido"]),
        (5, ["Avaliação e", "gate"], ["nDCG@10 vs.", "baselines e atual"]),
    ]
    baixo = [
        (6, ["Registro e", "publicação"], ["GitHub Releases"]),
        (7, ["API de", "recomendação"], ["FastAPI no Render", "top-50 pré-calc."]),
        (8, ["Página web"], ["GitHub Pages", "busca e filtros"]),
        (9, ["Usuário"], ["recebe, entende", "e avalia"]),
        (10, ["Monitoramento"], ["voto anônimo,", "tempo e erros"]),
    ]
    ty = top_y0 + 16
    by = bot_y0 + 16
    xs = [6 + i * (bw + g) for i in range(5)]
    for i, (n, t, s) in enumerate(topo):
        caixa_etapa(d, xs[i], ty, bw, bh, n, t, s, AZUL)
        if i < 4:
            seta(d, xs[i] + bw + 1, ty + bh / 2, xs[i + 1] - 1, ty + bh / 2, CINZA)
    # baixo: 6 na direita, 10 na esquerda
    for i, (n, t, s) in enumerate(baixo):
        x = xs[4 - i]
        caixa_etapa(d, x, by, bw, bh, n, t, s, VERDE)
        if i < 4:
            seta(d, x - 1, by + bh / 2, xs[3 - i] + bw + 1, by + bh / 2, CINZA)

    # 5 -> 6 (aprovado)
    xm = xs[4] + bw / 2
    seta(d, xm, ty - 1, xm, by + bh + 1, AZUL, 1.3)
    d.add(String(xm - 4, ty - 15, "aprovado", fontName="Arial-Italic", fontSize=6.6, fillColor=AZUL,
                 textAnchor="end"))
    d.add(String(xm - 4, ty - 24, "reprovado: mantém a", fontName="Arial-Italic", fontSize=6.3,
                 fillColor=LARANJA, textAnchor="end"))
    d.add(String(xm - 4, ty - 31.5, "versão anterior no ar", fontName="Arial-Italic", fontSize=6.3,
                 fillColor=LARANJA, textAnchor="end"))

    # laço de feedback 10 -> 5
    x10 = xs[0] + bw / 2
    yl = 9
    x5 = xs[4] + bw - 10
    ymeio = (ty + by + bh) / 2
    d.add(PolyLine([x10, by - 1, x10, yl, loop_x, yl, loop_x, ymeio, x5, ymeio],
                   strokeColor=LARANJA, strokeWidth=1.1))
    seta(d, x5, ymeio, x5, ty - 1, LARANJA)
    d.add(String(W / 2, 1.5, "voto útil / não útil, tempo de resposta e erros voltam para a avaliação (etapa 5)",
                 fontName="Arial-Italic", fontSize=6.6, fillColor=LARANJA, textAnchor="middle"))
    return d


# ============================================================================
# Página
# ============================================================================
def rodape(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(LARANJA)
    canvas.setLineWidth(1.4)
    canvas.line(20 * mm, A4[1] - 13 * mm, A4[0] - 20 * mm, A4[1] - 13 * mm)
    canvas.setFont("Arial", 7.8)
    canvas.setFillColor(CINZA)
    canvas.drawString(20 * mm, 11 * mm, "PlayMatch · Entrega Final do Sistema Baseado em IA")
    canvas.drawRightString(A4[0] - 20 * mm, 11 * mm, f"Página {doc.page}")
    canvas.restoreState()


# ============================================================================
# Conteúdo
# ============================================================================
def montar():
    st = []
    C = CONFIG

    # ---------------- Capa / abertura ----------------
    st.append(p("PlayMatch", "titulo"))
    st.append(Spacer(1, 3))
    st.append(p("Entrega Final do Sistema Baseado em IA", "subtitulo"))
    st.append(Spacer(1, 8))
    st.append(tabela([
        ["Equipe", "Luisa e Lucas Giovani"],
        ["Entrega", "06/12/2026"],
        ["Versão do sistema", "1.0"],
        ["Versão do modelo em produção", f'{v("versao_modelo", "versão do modelo")} — publicada em '
                                         f'{v("data_versao", "data da versão")}'],
        ["Acesso ao sistema", link("url_pagina", "URL da página")],
        ["Documentos anteriores", "Lista de Requisitos, Arquitetura, Plano de Execução dos Testes, "
                                  "Especificação da Publicação e Roadmap"],
    ], [52, 118], cab=False, negrito_col0=True,
        estilo_extra=[("BACKGROUND", (0, 0), (0, -1), ZEBRA), ("LINEBEFORE", (0, 0), (0, -1), 3, LARANJA)]))
    st.append(Spacer(1, 10))
    st.append(p(
        "Este documento reúne a entrega final do PlayMatch: a descrição atualizada do sistema e de seus "
        "requisitos (seção 1), a construção, o treino, o teste e a validação do modelo de IA, com o alinhamento "
        "aos princípios éticos do Time (seção 2), a visão geral da arquitetura (seção 3), os testes realizados "
        "(seção 4) e as instruções de acesso e uso (seção 5)."))

    # ---------------- 1. Descrição ----------------
    st.append(p("1. Descrição geral do sistema", "h1"))
    st.append(p("1.1 O que é o PlayMatch", "h2"))
    st.append(p(
        "O PlayMatch é uma página web pública que recomenda jogos de PC por <b>afinidade de público</b>: "
        "dois jogos são compatíveis quando o mesmo grupo de jogadores dedica horas aos dois, mesmo que "
        "sejam de gêneros diferentes. O usuário informa de 1 a 5 jogos de que gostou, sem login, e recebe as "
        "10 melhores recomendações. Cada recomendação traz uma explicação com números verificáveis "
        "(por exemplo, “X% de quem jogou mais de N horas de A também jogou B”), um nível de confiança "
        "(alta, média ou baixa) e pode ser filtrada por faixa de preço e por gênero diferente dos jogos "
        "informados. O usuário pode marcar cada sugestão como útil ou não útil, de forma anônima."))
    st.append(p(
        "O sistema tem duas partes. O <b>pipeline offline</b>, executado no GitHub Actions, coleta e anonimiza "
        "os dados, monta a matriz usuário × jogo, treina os modelos, avalia a nova versão contra os baselines e "
        "só publica versões aprovadas pelo gate de qualidade. O <b>serviço online</b> (API FastAPI e página web) "
        "consulta apenas resultados pré-calculados, o que mantém a resposta rápida e o serviço no ar mesmo se o "
        "pipeline ou a Steam Web API falharem. Nenhum modelo de linguagem de terceiros é usado: toda "
        "recomendação vem de modelos treinados pelo Time, que podem ser inspecionados e explicados."))
    st.append(p("1.2 O que está na versão 1.0", "h2"))
    st.extend(bullets([
        "Busca de jogos com autocompletar e seleção de 1 a 5 jogos, sem login.",
        "Lista com as 10 melhores recomendações, cada uma com explicação e nível de confiança.",
        "Filtros por faixa de preço (incluindo gratuitos) e por gênero diferente.",
        "Voto útil / não útil anônimo em cada recomendação.",
        "Seção pública com a versão do modelo, suas métricas e as limitações da base de dados.",
        "Coleta diária incremental pela Steam Web API e retreino semanal com gate de qualidade.",
    ]))
    st.append(p(f"<b>Simplificações em relação ao planejado:</b> {v('simplificacoes', 'o que foi simplificado ou adiado na v1.0, ou “Nenhuma.”')}"))
    st.append(p(
        "<b>Fora do escopo da versão 1.0:</b> login com conta Steam, recomendação personalizada a partir da "
        "biblioteca do usuário, interface de chatbot e aplicativo mobile nativo. Esses itens estão no roadmap "
        "(seção 6)."))

    st.append(p("1.3 Requisitos funcionais", "h2"))
    rf = [
        ("RF01", "Buscar jogos com autocompletar e selecionar de 1 a 5 jogos, sem login."),
        ("RF02", "Exibir nível de confiança (alta, média, baixa) em cada recomendação; jogos com poucos dados "
                 "(partida a frio) são marcados como baixa confiança."),
        ("RF03", "Retornar as 10 melhores recomendações, sem os jogos informados e sem duplicatas."),
        ("RF04", "Publicar uma nova versão do modelo só se o nDCG@10 não for inferior ao da versão em produção."),
        ("RF05", "Explicar cada recomendação com números verificáveis na base agregada."),
        ("RF06", "Filtrar por faixa de preço e por gênero diferente dos jogos informados."),
        ("RF07", "Permitir voto útil / não útil anônimo em cada recomendação."),
        ("RF08", "Manter uma seção pública com versão, métricas e limitações do modelo."),
        ("RF09", "Coletar dados diariamente pela Steam Web API, de forma incremental e só de perfis públicos."),
        ("RF10", "Anonimizar o SteamID com hash e salt antes de qualquer gravação."),
        ("RF11", "Limpar os dados e montar a matriz usuário × jogo com log(1 + horas)."),
        ("RF12", "Retreinar semanalmente e pré-calcular os 50 vizinhos mais próximos de cada jogo."),
        ("RF13", "Avaliar cada versão offline e comparar com os baselines de popularidade e de tags."),
        ("RF14", "Registrar cada versão (data, volume de dados, parâmetros, métricas) e permitir restaurar versões."),
        ("RF15", "Usar métricas de uso e feedback como insumo da avaliação das próximas versões."),
    ]
    st.append(tabela([["ID", "Requisito funcional"]] + [[a, b] for a, b in rf], [16, 154], negrito_col0=True))

    st.append(p("1.4 Requisitos não funcionais", "h2"))
    rnf = [
        ("RNF01", "Desempenho", "Resposta em até 2 s em 95% das consultas."),
        ("RNF02", "Privacidade e LGPD", "Nenhum dado pessoal do visitante; SteamIDs só como hash; dados brutos "
                                       "descartados após a agregação."),
        ("RNF03", "Qualidade mínima", "O modelo em produção supera os baselines de popularidade e de tags em nDCG@10."),
        ("RNF04", "Robustez", "O serviço continua respondendo com os artefatos vigentes se o pipeline ou a "
                              "Steam Web API falharem."),
        ("RNF05", "Independência", "Sem modelos de linguagem ou serviços de IA de terceiros."),
        ("RNF06", "Equidade", "Controle do viés de popularidade; nenhum atributo pessoal como entrada do modelo."),
        ("RNF07", "Reprodutibilidade", "Semente fixa, conjunto de teste congelado e versões registradas com métricas."),
        ("RNF08", "Usabilidade", "Página responsiva, leve e acessível em navegadores recentes."),
        ("RNF09", "Eficiência e custo", "Treino em CPU e publicação em planos gratuitos, sem cartão de crédito."),
        ("RNF10", "Conformidade", "Respeito aos termos e ao limite diário de chamadas da Steam Web API."),
    ]
    st.append(tabela([["ID", "Tema", "Requisito não funcional"]] + [list(r) for r in rnf], [17, 33, 120],
                     negrito_col0=True))

    # ---------------- 2. Modelo ----------------
    st.append(PageBreak())
    st.append(p("2. Construção, treino, teste e validação do modelo de IA", "h1"))
    st.append(p("2.1 Princípios éticos do Time", "h2"))
    st.append(p(
        "O Time adotou cinco princípios para orientar todas as decisões sobre dados e modelo. A tabela "
        "mostra o que cada um significa no PlayMatch e onde ele aparece no processo. Ao longo da seção, "
        "as decisões trazem entre colchetes o princípio que atendem."))
    st.append(tabela([
        ["Princípio", "Como o PlayMatch o aplica", "Requisitos"],
        ["Privacidade", "Só dados públicos; SteamID com hash e salt antes de gravar; dados brutos descartados; "
                        "voto sem IP, cookie ou identificador; salt e chaves fora do código.", "RF10, RNF02"],
        ["Equidade", "Normalização por popularidade (PMI ou lift) para não favorecer sempre os mesmos títulos; "
                     "cobertura e novidade medidas a cada versão; métricas por segmento; nenhum atributo pessoal "
                     "entra no modelo.", "RNF06"],
        ["Explicabilidade", "Modelos inspecionáveis; cada sugestão diz por que foi feita, com uma porcentagem "
                            "que pode ser recalculada na base agregada.", "RF05"],
        ["Transparência", "Seção pública com versão, métricas, composição da amostra e limitações; nível de "
                          "confiança visível em cada sugestão.", "RF02, RF08"],
        ["Robustez e responsabilização", "Gate de qualidade, versões registradas e restauráveis, reprodutibilidade "
                                         "com semente fixa, serviço que não depende do pipeline para responder. "
                                         "O sistema sugere; a decisão é sempre do usuário.",
         "RF04, RF14, RNF03, RNF04, RNF07"],
    ], [33, 104, 33], negrito_col0=True))

    st.append(p("2.2 Coleta de dados", "h2"))
    st.append(tabela([
        ["Fonte", "O que fornece", "Como é coletada"],
        ["<b>Game Recommendations on Steam</b> (Kaggle, licença CC0)",
         "Pares usuário–jogo com horas jogadas e metadados dos jogos. Usuários já anonimizados na origem.",
         "Baixada uma única vez pela API do Kaggle, convertida em Parquet agregado e guardada como release."],
        ["<b>Steam Web API</b> (uso autorizado pelo professor)",
         "Bibliotecas de perfis públicos e jogos lançados depois do recorte do dataset.",
         "Job diário no GitHub Actions, incremental, que para ao atingir a cota diária e retoma de onde parou."],
        ["<b>Dados públicos da loja Steam</b>",
         "Preço, tags, gêneros e descrição de cada jogo.",
         "Coletados com os metadados; alimentam o modelo de conteúdo, os filtros e o baseline por tags."],
    ], [42, 64, 64]))
    st.append(Spacer(1, 4))
    st.extend(bullets([
        "Perfis privados são ignorados e nenhum registro deles é gravado. [Privacidade]",
        "O SteamID passa por hash com salt antes de qualquer gravação; o salt fica no GitHub Secrets, fora do "
        "repositório. Os dados brutos são descartados depois da agregação. [Privacidade]",
        "A coleta respeita o limite diário de chamadas e os termos da Steam Web API (RNF10). [Robustez e responsabilização]",
        "A origem de cada registro (Kaggle ou API) é mantida como metadado agregado, para analisar as fontes "
        "separadamente e declarar a composição da amostra. [Transparência]",
    ]))

    st.append(p("2.3 Limpeza e preparação", "h2"))
    st.extend(bullets([
        "Remoção de registros inválidos (tipos errados, nulos, horas negativas) e de duplicatas do par usuário–jogo.",
        "Remoção de jogos com pouquíssimos jogadores e de bibliotecas com horas zeradas (jogos de pacote nunca abertos).",
        "Matriz esparsa usuário × jogo (SciPy), em que cada célula vale <b>log(1 + horas)</b>. O logaritmo reduz o "
        "peso de quem joga um título por milhares de horas, para que poucos jogadores extremos não dominem a "
        "similaridade. [Equidade]",
        f"O limiar de horas que conta como “jogou” é um hiperparâmetro escolhido no conjunto de validação. "
        f"Valor em produção: {v('limiar_horas', 'limiar de horas')}.",
        "Só entram identificador anonimizado, jogo, horas e metadados do jogo. Nenhum atributo pessoal "
        "(idade, país, gênero) é usado. [Privacidade, Equidade]",
    ]))
    st.append(tabela([
        ["Volume usado no treino da versão em produção", "Valor"],
        ["Usuários (anonimizados)", v("n_usuarios", "nº de usuários")],
        ["Jogos", v("n_jogos", "nº de jogos")],
        ["Interações usuário–jogo", v("n_interacoes", "nº de interações")],
        ["Composição da amostra (Kaggle / Steam Web API)",
         f'{v("pct_kaggle", "% Kaggle")} / {v("pct_api", "% API")}'],
        ["Registros removidos na limpeza", v("pct_removidos", "% removidos")],
    ], [110, 60]))

    st.append(p("2.4 Seleção dos algoritmos", "h2"))
    st.append(p(
        "O núcleo é um sistema de recomendação por <b>filtragem colaborativa com feedback implícito</b> "
        "(horas jogadas, e não notas). Foram escolhidos algoritmos que rodam em CPU, cabem em hospedagem "
        "gratuita e geram resultados explicáveis:"))
    st.append(tabela([
        ["Componente", "Algoritmo", "Por que foi escolhido"],
        ["Modelo principal", "Filtragem colaborativa <b>item-item</b> com similaridade normalizada por "
                             "popularidade (<b>PMI</b> ou lift) sobre a coocorrência de jogadores acima do limiar de horas.",
         "Captura jogos de gêneros diferentes com o mesmo público e gera explicações diretas. A normalização "
         "evita que títulos muito populares pareçam compatíveis com tudo. [Explicabilidade, Equidade]"],
        ["Modelo alternativo", "<b>ALS</b> (Alternating Least Squares) para feedback implícito, biblioteca <i>implicit</i>.",
         "Fatoração eficiente em matrizes esparsas grandes, em CPU. É comparado ao item-item na avaliação."],
        ["Partida a frio", "Recomendação por conteúdo: <b>TF-IDF</b> sobre tags, gêneros e descrição, com "
                           "similaridade de cosseno (scikit-learn).",
         "Jogos novos ainda não têm jogadores suficientes. Essas sugestões saem marcadas como baixa confiança. [Transparência]"],
        ["Combinação", "<b>Híbrido ponderado</b>: o peso do colaborativo cresce com o número de jogadores do jogo.",
         "Transição suave entre conteúdo e comportamento, sem regras manuais por jogo."],
        ["Nível de confiança", "Faixas alta / média / baixa pelo número de jogadores em comum entre os jogos.",
         "Mostra ao usuário quando a sugestão tem pouca evidência. [Transparência, Robustez]"],
    ], [27, 68, 75], negrito_col0=True))
    st.append(Spacer(1, 4))
    st.append(p("A similaridade e a explicação são calculadas assim, em que U<sub>A</sub> é o conjunto de "
                "jogadores acima do limiar no jogo A e |U| o total de jogadores da base:"))
    st.append(p("PMI(A, B) = log [ P(A, B) / ( P(A) · P(B) ) ],  com  P(A) = |U<sub>A</sub>| / |U|  e  "
                "P(A, B) = |U<sub>A</sub> ∩ U<sub>B</sub>| / |U|", "formula"))
    st.append(p("Explicação exibida: |U<sub>A</sub> ∩ U<sub>B</sub>| / |U<sub>A</sub>| = "
                "“X% de quem jogou mais de N h de A também jogou B”", "formula"))
    st.append(p(f"Faixas de confiança em produção: {v('faixas_confianca', 'limiares das faixas alta/média/baixa')}."))
    st.append(p(
        "Alternativas descartadas: modelos de linguagem e serviços de IA prontos (contrariam RNF05, não são "
        "explicáveis da mesma forma e exigem cartão de crédito em nuvem paga) e redes neurais profundas "
        "(precisam de GPU e não se justificam para o tamanho do problema)."))

    st.append(p("2.5 Treino", "h2"))
    st.extend(bullets([
        "Workflow semanal no GitHub Actions, em CPU: junta a base do Kaggle aos dados coletados pela API, "
        "monta a matriz, treina item-item, ALS e TF-IDF e combina no híbrido.",
        "Hiperparâmetros (limiar de horas, número de vizinhos, fatores latentes e regularização do ALS) escolhidos "
        "por busca em grade <b>somente no conjunto de validação</b>; o teste fica reservado para a avaliação final.",
        "Ao final, pré-calcula os 50 vizinhos mais próximos de cada jogo. A API carrega só essa tabela e os "
        "metadados, e não a matriz completa, o que cabe nos 512 MB do plano gratuito.",
        "Semente fixa registrada com a versão, para que o treino possa ser reproduzido. [Robustez e responsabilização]",
        "Plano B: se o treino com a base completa não couber nos limites do runner, ele roda localmente e os "
        "artefatos são enviados como release, passando pelo mesmo gate.",
    ]))

    st.append(p("2.6 Teste e validação", "h2"))
    st.append(p(
        "<b>Protocolo.</b> Divisão temporal (as interações mais recentes ficam para validação e teste) combinada com "
        "<i>leave-n-out</i>: para cada usuário de teste com pelo menos 5 jogos acima do limiar, 20% dos jogos "
        "(mínimo 1) são escondidos e o modelo tenta recuperá-los a partir dos demais. O conjunto de teste é "
        "congelado em cada ciclo, para que a versão candidata e a atual sejam comparadas nas mesmas condições."))
    st.append(p(
        "<b>Métricas.</b> Precision@10, Recall@10 e nDCG@10 medem qualidade; cobertura do catálogo e novidade medem "
        "o viés de popularidade. O nDCG@10 é a métrica de decisão, com intervalo de confiança de 95% por bootstrap "
        "(mil reamostragens sobre os usuários de teste)."))
    cab = ["Modelo", "Precision@10", "Recall@10", "nDCG@10", "Cobertura", "Novidade"]
    nomes_met = ["Precision@10", "Recall@10", "nDCG@10", "cobertura", "novidade"]
    linhas = [cab]
    for nome, vals in C["metricas"].items():
        linha = [nome]
        for k, x in enumerate(vals):
            linha.append(x if x not in (None, "") else ph(f"{nomes_met[k]} — {nome}", curto=True))
        linhas.append(linha)
    st.append(KeepTogether([
        p(C.get("titulo_metricas") or f"Resultados no conjunto de teste (versão {v('versao_modelo', 'versão do modelo')}):", "corpo"),
        tabela(linhas, [44, 26, 25, 25, 25, 25], negrito_col0=True),
        p(f"Modelo em produção: {v('modelo_em_producao', 'modelo escolhido')}. "
          f"IC 95% do nDCG@10: {v('ic_ndcg_producao', 'IC 95% do nDCG@10')}.", "legenda"),
    ]))
    st.append(p(
        "<b>Gate de qualidade.</b> Uma versão só é publicada se (a) o nDCG@10 for maior que o dos dois baselines "
        "(RNF03) e (b) não for inferior ao da versão em produção (RF04). Cobertura e novidade precisam superar as "
        "do baseline de popularidade. Se qualquer critério falhar, nada é publicado e a versão anterior continua "
        "no ar. [Robustez e responsabilização]"))
    st.append(p("<b>Validação além da métrica de teste.</b> Cada versão candidata também passa por:"))
    st.extend(bullets([
        "comparação entre item-item, ALS e híbrido, com o melhor indo para produção;",
        "ablação da normalização por popularidade (item-item com e sem PMI), para confirmar que ela aumenta "
        "cobertura e novidade sem perder mais de 5% de nDCG@10; [Equidade]",
        "análise por segmento (jogos populares × cauda longa; origem Kaggle × API), com os segmentos em que o "
        "modelo perde para um baseline declarados como limitação; [Equidade, Transparência]",
        "partida a frio, calibração do nível de confiança (precisão decrescente de alta para baixa) e "
        "sensibilidade a perturbações (10% das interações removidas e variação do limiar de horas);",
        "revisão qualitativa dos vizinhos de 20 jogos-âncora que a equipe conhece bem;",
        "validação contínua: o voto útil / não útil, o tempo de resposta e os erros entram na avaliação das "
        "versões seguintes. O voto é um sinal ruidoso e complementa, sem substituir, a avaliação offline.",
    ]))
    st.append(p("<b>Vieses conhecidos da base.</b> O dataset do Kaggle só contém usuários que escreveram review e só "
                "os jogos que eles avaliaram, enquanto a Steam Web API traz bibliotecas completas. Por isso as "
                "métricas são calculadas também por origem, e a composição da amostra é registrada com cada "
                "versão e exibida na seção pública da página. [Transparência]"))

    # ---------------- 3. Arquitetura ----------------
    st.append(PageBreak())
    st.append(p("3. Visão geral da arquitetura", "h1"))
    st.append(p(
        "A arquitetura separa o <b>pipeline offline</b>, que coleta dados, treina e avalia o modelo em jobs "
        "agendados, do <b>serviço online</b>, que só consulta resultados já calculados. Essa separação mantém a "
        "página rápida (RNF01) e no ar mesmo se o pipeline falhar (RNF04)."))
    st.append(p("Figura 1 — Arquitetura e fluxo de atividades do PlayMatch", "figtit"))
    st.append(figura_arquitetura())
    st.append(p("As etapas 1 a 5 rodam no pipeline offline; as etapas 6 a 10, no serviço online. A seta laranja é o "
                "ciclo de evolução: feedback e métricas de uso voltam para a avaliação, e o modelo só é substituído "
                "quando uma nova versão passa no gate de qualidade.", "legenda"))
    st.append(tabela([
        ["Etapa", "O que acontece"],
        ["1. Fontes de dados", "Dataset do Kaggle (CC0), Steam Web API e dados públicos da loja."],
        ["2. Coleta e anonimização", "Job diário incremental; hash com salt no SteamID; dados brutos descartados."],
        ["3. Limpeza e matriz", "Remove registros inválidos; matriz esparsa com log(1 + horas)."],
        ["4. Treino", "Semanal: item-item, ALS, TF-IDF e híbrido; pré-cálculo dos 50 vizinhos por jogo."],
        ["5. Avaliação e gate", "Compara com baselines e com a versão atual em nDCG@10; reprova versões piores."],
        ["6. Registro e publicação", "Versão aprovada vira GitHub Release com data, volume, parâmetros e métricas; "
                                     "o deploy hook do Render recarrega a API."],
        ["7. API de recomendação", "FastAPI recebe 1 a 5 jogos, combina os vizinhos, remove os informados, aplica "
                                   "filtros e devolve os 10 melhores com explicação e confiança."],
        ["8. Página web", "Busca, resultados, filtros, voto e seção pública do modelo."],
        ["9. Usuário", "Analisa as sugestões e as justificativas e decide o que jogar."],
        ["10. Monitoramento", "Registra voto, tempo de resposta e erros, sem dados pessoais, no Supabase."],
    ], [42, 128], negrito_col0=True))
    st.append(p("Plataformas e tecnologias", "h2"))
    st.append(tabela([
        ["Camada", "Tecnologia / plataforma", "Observação"],
        ["Pipeline e treino", "Python, pandas, SciPy, scikit-learn, implicit", "Tudo em CPU (RNF09)."],
        ["Agendamento e CI", "GitHub Actions (repositório público)", "Coleta diária, retreino semanal, testes a cada push."],
        ["Artefatos do modelo", "GitHub Releases (Parquet)", "Permite restaurar versões antigas (RF14)."],
        ["API", "FastAPI + Uvicorn no Render (Free Web Service)", "512 MB de RAM; hiberna após 15 min sem tráfego."],
        ["Página", "HTML, CSS e JavaScript no GitHub Pages", "Publicação automática a cada push."],
        ["Feedback, logs e versões", "PostgreSQL no Supabase (plano Free)", "Sem IP nem identificador do visitante."],
        ["Segredos", "GitHub Secrets e variáveis do Render", "Chave da Steam, token do Kaggle, salt e credenciais."],
    ], [36, 64, 70], negrito_col0=True))
    st.append(Spacer(1, 4))
    st.append(p("Para contornar a hibernação do plano gratuito, um workflow agendado faz uma requisição à API a "
                "cada 10 minutos. O CORS da API aceita apenas o domínio da página."))

    # ---------------- 4. Testes ----------------
    st.append(PageBreak())
    st.append(p("4. Testes realizados", "h1"))
    st.append(p(
        "Os testes seguiram o Plano de Execução dos Testes em três níveis, na ordem: modelo e dados (que definem a "
        "versão candidata), integração (pipeline e API ligados) e interação do usuário, terminando com uma rodada "
        "de regressão com o golden set e os casos bloqueantes. Cada caso está ligado aos requisitos que verifica."))
    st.append(tabela([
        ["Nível", "Pergunta que responde", "Como foi testado", "Casos"],
        ["Modelo de IA", "O modelo é bom, confiável e avaliado de forma justa?",
         "Scripts de avaliação com pytest, pandas e SciPy; protocolo da seção 2.6; revisão qualitativa.", "TM01–TM20"],
        ["Integração", "Componentes de IA, API e pipeline funcionam juntos e cumprem os requisitos?",
         "Testes unitários e de contrato a cada push; pytest com o cliente de teste do FastAPI sobre uma fixture "
         "sintética (≈50 jogos e 500 usuários); golden set de 30 consultas; pipeline fim a fim com Steam Web API "
         "simulada (mock); carga com Locust.", "TI01–TI32"],
        ["Interação do usuário", "O usuário atinge o objetivo, entende o que vê e confia no que recebe?",
         "Playwright no fluxo principal; Lighthouse; 3 larguras de tela e 4 navegadores; navegação por teclado; "
         "sessões de usabilidade com jogadores; testes exploratórios.", "TU01–TU22"],
    ], [27, 44, 76, 23], negrito_col0=True))

    # Casos
    TM = [
        ("TM01", "Qualidade dos dados agregados", "RF11"), ("TM02", "Regras de limpeza e matriz log(1+h)", "RF11"),
        ("TM03", "Divisão temporal e leave-n-out sem vazamento", "RF13, RNF07"),
        ("TM04", "Separação entre validação e teste", "RF13"),
        ("TM05", "Métricas dos três modelos com IC 95%", "RF12, RF13"),
        ("TM06", "Modelo × baselines em nDCG@10", "RNF03, RF13"), ("TM07", "Candidata × versão em produção", "RF04"),
        ("TM08", "Cobertura e novidade × popularidade", "RF13, RNF06"),
        ("TM09", "Ablação da normalização (PMI ou lift)", "RNF06"), ("TM10", "Partida a frio com TF-IDF", "RF02, RF12"),
        ("TM11", "Calibração do nível de confiança", "RF02"), ("TM12", "Transição do híbrido", "RF12"),
        ("TM13", "Sensibilidade a perturbações", "RF13, RNF03"), ("TM14", "Análise por segmento", "RNF06, RF08"),
        ("TM15", "Reprodutibilidade do treino", "RNF07"), ("TM16", "Consistência das explicações (100 pares)", "RF05"),
        ("TM17", "Auditoria de atributos pessoais", "RNF06, RNF02"), ("TM18", "Tabela dos 50 vizinhos", "RF12"),
        ("TM19", "Treino em CPU, sem LLM", "RNF09, RNF05"), ("TM20", "Revisão qualitativa de 20 âncoras", "RF13, RNF06"),
    ]
    TI = [
        ("TI01", "Consulta com 1 jogo", "RF01–RF03, RF05"), ("TI02", "Consulta com 5 jogos", "RF01, RF03"),
        ("TI03", "Entradas inválidas (0, 6, inexistente, repetido)", "RF01"), ("TI04", "Jogo novo (partida a frio)", "RF02"),
        ("TI05", "Faixas de confiança nas fronteiras", "RF02"), ("TI06", "Explicação verificável", "RF05"),
        ("TI07", "Filtro de preço", "RF06"), ("TI08", "Filtro de gênero diferente", "RF06"),
        ("TI09", "Filtros com poucos resultados", "RF03, RF06"), ("TI10", "Desempenho sob carga (Locust)", "RNF01"),
        ("TI11", "Primeira consulta após inatividade", "RNF01, RNF09"),
        ("TI12", "Serviço sem pipeline e sem Steam Web API", "RNF04"), ("TI13", "Pipeline fim a fim", "RF11–RF13"),
        ("TI14", "Gate reprova versão pior que a atual", "RF04"), ("TI15", "Gate reprova abaixo dos baselines", "RNF03"),
        ("TI16", "Gate aprova versão melhor", "RF04, RF14"), ("TI17", "Registro de versão", "RF14, RNF07"),
        ("TI18", "Restauração de versão anterior", "RF14, RNF07"), ("TI19", "Artefato ausente ou corrompido", "RNF04, RF14"),
        ("TI20", "Reprodutibilidade fim a fim", "RNF07"), ("TI21", "Agendamento dos jobs", "RF09, RF12"),
        ("TI22", "Metadados públicos do modelo", "RF08"), ("TI23", "Coleta incremental e limite de chamadas", "RF09, RNF10"),
        ("TI24", "Somente perfis públicos", "RF09, RNF02"), ("TI25", "Anonimização", "RF10, RNF02"),
        ("TI26", "Descarte dos dados brutos", "RNF02"), ("TI27", "Termos da Steam Web API", "RNF10"),
        ("TI28", "Ausência de modelos de linguagem", "RNF05"), ("TI29", "Implantação em hospedagem gratuita", "RNF09"),
        ("TI30", "Registro do voto", "RF07, RNF02"), ("TI31", "Tempo de resposta e erros", "RF15"),
        ("TI32", "Feedback na avaliação", "RF15"),
    ]
    TU = [
        ("TU01", "Acesso sem login", "RF01, RNF02"), ("TU02", "Autocompletar", "RF01"),
        ("TU03", "Selecionar de 1 a 5 jogos", "RF01"), ("TU04", "Limite de 5 jogos", "RF01"),
        ("TU05", "Remover jogo e atualizar", "RF01, RF03"), ("TU06", "Lista de 10 recomendações", "RF03"),
        ("TU07", "Explicação compreensível", "RF05"), ("TU08", "Nível de confiança visível", "RF02"),
        ("TU09", "Filtro de preço", "RF06"), ("TU10", "Filtro de gênero diferente", "RF06"),
        ("TU11", "Combinação e limpeza de filtros", "RF06"), ("TU12", "Voto útil e não útil", "RF07"),
        ("TU13", "Anonimato do voto", "RF07, RNF02"), ("TU14", "Seção pública do modelo", "RF08"),
        ("TU15", "Carregamento e tempo percebido", "RNF01, RNF08"), ("TU16", "Falha da API", "RNF04, RNF08"),
        ("TU17", "Responsividade (360, 768, 1366 px)", "RNF08"), ("TU18", "Navegadores", "RNF08"),
        ("TU19", "Leveza da página (Lighthouse)", "RNF08, RNF09"), ("TU20", "Acessibilidade básica", "RNF08"),
        ("TU21", "Teste de usabilidade com usuários", "vários"), ("TU22", "Utilidade percebida", "RF07, RF15"),
    ]

    CORES_RES = {"Aprovado": "#2E7D52", "Reprovado": "#B3261E", "Parcial": "#C0661A", "Não executado": "#5F6673"}
    contagem = {"Aprovado": 0, "Reprovado": 0, "Parcial": 0, "Não executado": 0, "pendente": 0}

    def res(cid):
        r = C["resultados"].get(cid)
        obs = C["observacoes"].get(cid)
        if not r:
            contagem["pendente"] += 1
            PENDENTES.append(f"resultado {cid}")
            txt = '<font backColor="#FFE97A">[PREENCHER]</font>'
        else:
            contagem[r] = contagem.get(r, 0) + 1
            txt = f'<font color="{CORES_RES.get(r, "#1F2328")}"><b>{r}</b></font>'
        if obs:
            txt += f'<br/><font size="7.4" color="#5F6673">{obs}</font>'
        return txt

    def tab_casos(lista):
        return tabela([["ID", "Caso de teste", "Requisitos", "Resultado"]] +
                      [[a, b, c, res(a)] for a, b, c in lista], [15, 85, 32, 38], negrito_col0=True)

    corpo_casos = []
    corpo_casos.append(p("4.1 Testes do modelo de IA e dos dados", "h2"))
    corpo_casos.append(tab_casos(TM))
    corpo_casos.append(p("4.2 Testes de integração", "h2"))
    corpo_casos.append(tab_casos(TI))
    corpo_casos.append(p("4.3 Testes da interação do usuário", "h2"))
    corpo_casos.append(tab_casos(TU))

    # resumo (calculado depois das tabelas)
    total = len(TM) + len(TI) + len(TU)
    st.append(Spacer(1, 6))
    resumo_idx = len(st)  # placeholder; preenchido abaixo
    st.extend(corpo_casos)

    if contagem["pendente"] == total:
        resumo_txt = (f"<b>Resumo:</b> {total} casos de teste no total (20 do modelo, 32 de integração e 22 de "
                      f"interação). {ph('resumo dos resultados — preencha CONFIG[resultados]')}")
    else:
        resumo_txt = (f"<b>Resumo:</b> {total} casos de teste. Aprovados: {contagem['Aprovado']}; parciais: "
                      f"{contagem['Parcial']}; reprovados: {contagem['Reprovado']}; não executados: "
                      f"{contagem['Não executado']}"
                      + (f"; sem resultado informado: {contagem['pendente']}" if contagem["pendente"] else "") + ".")
    if C.get("nota_testes"):
        st.insert(resumo_idx, p(C["nota_testes"]))
    st.insert(resumo_idx, caixa(resumo_txt))

    st.append(p("4.4 Resultados de desempenho e usabilidade", "h2"))
    st.append(tabela([
        ["Medida", "Meta", "Resultado"],
        ["Tempo de resposta, 95º percentil (TI10, API ativa)", "até 2 s (RNF01)", v("p95_ms", "p95 do teste de carga")],
        ["Taxa de erro sob carga (TI10)", "abaixo de 1%", v("taxa_erro", "taxa de erro")],
        ["Primeira consulta após hibernação (TI11)", "medir e mitigar", v("partida_frio_s", "tempo da partida a frio")],
        ["Lighthouse, simulação móvel (TU19)", "desempenho ≥ 80", v("lighthouse", "pontuação Lighthouse")],
        ["Participantes do teste de usabilidade (TU21)", "8 jogadores de PC", v("n_participantes", "nº de participantes")],
        ["Sucesso por tarefa T1–T6 (TU21)", "≥ 85% por tarefa", v("sucesso_tarefas", "sucesso por tarefa")],
        ["SUS médio (TU21)", "≥ 68", v("sus_medio", "SUS médio")],
        ["Compreensão da explicação e da confiança (TU07)", "≥ 80%", v("compreensao", "% de compreensão")],
        ["Recomendações avaliadas como úteis (TU22)", "referência: 60%", v("pct_uteis", "% de úteis")],
    ], [80, 40, 50]))
    st.append(p("Com poucos participantes, os resultados de usabilidade são indicativos, e não conclusivos. As "
                "tarefas foram: obter recomendações a partir de 3 jogos (T1), filtrar por preço (T2), achar uma "
                "sugestão de gênero diferente e explicar o motivo (T3), identificar uma sugestão de baixa confiança "
                "(T4), votar (T5) e localizar a versão e as métricas do modelo (T6).", "legenda"))
    st.append(p("4.5 Critérios de aprovação da entrega", "h2"))
    st.extend(bullets([
        "Todos os requisitos com pelo menos um caso executado (matriz de rastreabilidade do Plano de Testes).",
        "Casos bloqueantes aprovados: os que verificam RF04, RF10, RNF01, RNF02, RNF03 e RNF04 "
        "(TM06, TM07, TM13, TM17, TI10, TI11, TI12, TI14, TI15, TI16, TI19, TI24, TI25, TI26, TI30, TU01, TU13, "
        "TU15 e TU16).",
        "Nenhum defeito crítico ou alto em aberto; defeitos médios e baixos registrados como issues no GitHub.",
        "Modelo em produção atendendo aos critérios de aceitação da seção 2.6.",
    ]))

    # ---------------- 5. Acesso ----------------
    st.append(PageBreak())
    st.append(p("5. Acesso ao sistema e instruções de uso", "h1"))
    st.append(caixa(
        f"<b>Página do PlayMatch:</b> {link('url_pagina', 'URL da página')}<br/>"
        f"<b>API (documentação interativa do FastAPI):</b> "
        + (f'<link href="{C["url_api"]}/docs" color="#2E4A7D"><u>{C["url_api"]}/docs</u></link>'
           if str(C.get("url_api") or "").startswith("http") else link("url_api", "URL da API")) + "<br/>"
        f"<b>Código-fonte:</b> {link('url_repo', 'URL do repositório')}<br/>"
        "<b>Acesso:</b> público e gratuito, sem login e sem cadastro.",
        fundo=VERDE_CLARO, borda=VERDE))
    st.append(Spacer(1, 6))
    if C.get("nota_acesso"):
        st.append(caixa(C["nota_acesso"], fundo=colors.HexColor("#FFF4E5"), borda=LARANJA))
        st.append(Spacer(1, 4))
    st.append(p("Como usar", "h2"))
    st.extend(numerados([
        "Abra a página em um navegador recente (Chrome, Firefox, Edge ou Safari), no computador ou no celular.",
        "No campo de busca, digite pelo menos 3 letras do nome de um jogo de que você gostou e escolha-o na lista "
        "de sugestões. Repita para adicionar até 5 jogos. Para tirar um jogo da seleção, use o botão de remover "
        "ao lado dele.",
        "Peça as recomendações. A página mostra os 10 jogos com maior afinidade de público com os que você escolheu.",
        "Em cada recomendação, leia a <b>explicação</b> (por exemplo, “42% de quem jogou mais de 2 h de A também "
        "jogou B”) e o <b>nível de confiança</b>. Baixa confiança significa que há poucos jogadores em comum ou que "
        "o jogo é recente e foi sugerido pelo conteúdo (tags, gêneros e descrição), e não pelo comportamento dos "
        "jogadores.",
        "Se quiser, use os <b>filtros</b>: faixa de preço (jogos gratuitos contam como preço zero) e “gênero "
        "diferente”, que esconde jogos que compartilham gênero com os que você informou. Se os filtros deixarem "
        "menos de 10 resultados, a página avisa; basta relaxar os filtros.",
        "Marque cada recomendação como <b>útil</b> ou <b>não útil</b>. O voto é anônimo e ajuda a avaliar as "
        "próximas versões do modelo.",
        "Na seção pública do modelo, veja a versão em uso, a data do último treino, as métricas e as limitações "
        "da base de dados.",
    ]))
    st.append(p("Observações", "h2"))
    st.extend(bullets([
        "A API está em um plano gratuito que hiberna após 15 minutos sem tráfego. Um job mantém o serviço ativo, "
        "mas, se ele estiver hibernando, a primeira consulta pode levar cerca de 1 minuto. Nesse caso, aguarde ou "
        "use o botão de tentar novamente.",
        "As recomendações vêm de dados públicos e anonimizados da Steam e refletem o comportamento de jogadores "
        "da base, não uma avaliação de qualidade dos jogos. O sistema sugere; a decisão é sempre do usuário.",
        "Nenhum dado pessoal do visitante é coletado: não há login, cookies de rastreamento nem registro de IP.",
    ]))

    # ---------------- 6. Limitações e roadmap ----------------
    st.append(p("6. Limitações conhecidas e próximos passos", "h1"))
    st.extend(bullets([
        "<b>Viés da base:</b> o dataset do Kaggle só inclui quem escreveu review e não recebe atualizações; a coleta "
        "pela API reduz esse viés aos poucos, mas é limitada pela cota diária.",
        "<b>Jogos novos:</b> dependem do modelo de conteúdo até acumularem jogadores, por isso aparecem com baixa confiança.",
        "<b>Hospedagem gratuita:</b> a hibernação pode afetar a primeira consulta; os testes de carga medem a API "
        "ativa e reportam a partida a frio separadamente.",
    ]))
    st.append(p("<b>Versão 1.1 (consolidação):</b> concluir o que foi simplificado, usar o feedback acumulado para "
                "recalibrar os limiares de confiança e reordenar as sugestões, ampliar a coleta de jogos recentes e "
                "adicionar diversidade às listas (MMR). <b>Versão 2.0 (expansão):</b> login opcional com conta "
                "Steam e consentimento explícito, embeddings de descrição em CPU para a partida a frio e teste A/B "
                "entre o modelo atual e o candidato."))
    return st


def main():
    doc = BaseDocTemplate(SAIDA, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                          topMargin=18 * mm, bottomMargin=18 * mm,
                          title="PlayMatch — Entrega Final do Sistema Baseado em IA",
                          author="Luisa e Lucas Giovani")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=rodape)])
    doc.build(montar())
    print(f"PDF gerado: {SAIDA}")
    if PENDENTES:
        unicos = list(dict.fromkeys(PENDENTES))
        print(f"\n{len(unicos)} campos ainda a preencher (destacados em amarelo no PDF):")
        for x in unicos:
            print("  -", x)
    else:
        print("Nenhum campo pendente.")


if __name__ == "__main__":
    main()
