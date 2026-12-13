"""Interface gráfica do Alterados PDF.

As formas (cartões, botões e ícones) são desenhadas com o PyMuPDF, já usado pelo
aplicativo, para ficarem com bordas suaves. Os textos e campos são do Tkinter.
As coordenadas partem do layout base (1402 x 1077) e se adaptam à janela: os
cartões esticam na largura, a barra lateral encolhe em janelas estreitas e o
cabeçalho some em janelas baixas.
"""
from __future__ import annotations

import colorsys
import os
import queue
import sys
import threading
from pathlib import Path

ALTURA, ALTURA_SEM_TOPO = 1077, 927
LATERAL, LATERAL_COMPACTA = 236, 92
FRACAO_LARGURA, FRACAO_ALTURA = 0.60, 0.86  # parte da tela ocupada ao abrir
MENSAGEM_INICIAL = "Selecione o PDF geral e clique em Separar departamentos."

AZUL = {"cor": "#0a63e8", "escura": "#0750c4", "suave": "#e4efff", "caixa": "#e3e8f7",
        "desativada": "#9dbcf0"}
VERMELHO = {"cor": "#d5141f", "escura": "#a80d16", "suave": "#fde7e8", "caixa": "#f9e6e8",
            "desativada": "#eda3a8"}
TEMAS = {"magazan": AZUL, "supermercado": VERMELHO}

TITULO, TEXTO, APAGADO = "#08163f", "#17264d", "#56678c"
FUNDO, CARTAO, BORDA, VERDE = "#eef4fd", "#fbfdff", "#c9d3e8", "#14857e"


def _tingir(cor):
    """Troca os tons de azul (e o verde dos avisos) pelo vermelho, mantendo claro e escuro."""
    matiz, luz, saturacao = colorsys.rgb_to_hls(*(int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    if saturacao and 0.45 < matiz < 0.72:
        matiz = 0.99
    return "#" + "".join(f"{round(v * 255):02x}" for v in colorsys.hls_to_rgb(matiz, luz, saturacao))


def _rgb(cor):
    return tuple(int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _mistura(a, b, t):
    ca, cb = _rgb(a), _rgb(b)
    return "#" + "".join(f"{round((x + (y - x) * t) * 255):02x}" for x, y in zip(ca, cb))


class Pintor:
    """Desenha formas e ícones numa página PDF que vira a imagem de fundo."""

    def __init__(self, fitz, pagina, vermelho=False):
        self.f, self.p = fitz, pagina
        self.tom = _tingir if vermelho else str
        self.ox = self.oy = 0

    def pt(self, x, y):
        return self.f.Point(x + self.ox, y + self.oy)

    def ret(self, x0, y0, x1, y1, fundo=None, borda=None, raio=0, esp=1.5, opac=1):
        r = self.f.Rect(x0 + self.ox, y0 + self.oy, x1 + self.ox, y1 + self.oy)
        curva = min(0.5, raio / min(r.width, r.height)) if raio else None
        self.p.draw_rect(r, color=_rgb(self.tom(borda)) if borda else None, fill=_rgb(self.tom(fundo)) if fundo else None,
                         width=esp if borda else 0, radius=curva, fill_opacity=opac)

    def sombra(self, x0, y0, x1, y1, raio, cor="#4a6aa8"):
        for i in (8, 6, 4, 2):
            self.ret(x0 - i / 2, y0 - i / 2 + 3, x1 + i / 2, y1 + i / 2 + 3, fundo=cor, raio=raio + i / 2,
                     opac=0.022)

    def circulo(self, x, y, r, fundo=None, borda=None, esp=2):
        self.p.draw_circle(self.pt(x, y), r, color=_rgb(self.tom(borda)) if borda else None,
                           fill=_rgb(self.tom(fundo)) if fundo else None, width=esp if borda else 0)

    def forma(self, comandos, fundo=None, borda=None, esp=2, fechar=True, opac=1):
        """comandos: ("M", x, y), ("L", x, y) ou ("C", x1, y1, x2, y2, x, y)."""
        s = self.p.new_shape()
        atual = None
        for c in comandos:
            if c[0] == "M":
                atual = self.pt(*c[1:])
                continue
            if c[0] == "L":
                fim = self.pt(*c[1:])
                s.draw_line(atual, fim)
            else:
                fim = self.pt(*c[5:])
                s.draw_bezier(atual, self.pt(*c[1:3]), self.pt(*c[3:5]), fim)
            atual = fim
        s.finish(color=_rgb(self.tom(borda)) if borda else None, fill=_rgb(self.tom(fundo)) if fundo else None,
                 width=esp if borda else 0, closePath=fechar, lineCap=1, lineJoin=1, fill_opacity=opac)
        s.commit()

    def linha(self, pontos, cor, esp):
        comandos = [("M", *pontos[0])] + [("L", *p) for p in pontos[1:]]
        self.forma(comandos, borda=cor, esp=esp, fechar=False)

    # Ícones: (x, y) é o centro.
    def arquivo(self, x, y, cor, e=1.0):
        self.forma([("M", x - 9 * e, y - 12 * e), ("L", x + 3 * e, y - 12 * e), ("L", x + 10 * e, y - 5 * e),
                    ("L", x + 10 * e, y + 12 * e), ("L", x - 9 * e, y + 12 * e)], borda=cor, esp=2.3 * e)
        self.linha([(x + 2 * e, y - 11 * e), (x + 2 * e, y - 4 * e), (x + 9 * e, y - 4 * e)], cor, 2 * e)

    def pasta(self, x, y, cor, e=1.0, recorte=None):
        self.ret(x - 14 * e, y - 11 * e, x - 1 * e, y - 4 * e, fundo=cor, raio=2 * e)
        self.ret(x - 14 * e, y - 8 * e, x + 14 * e, y + 11 * e, fundo=cor, raio=3 * e)
        if recorte:
            self.ret(x - 9 * e, y - 3 * e, x + 14 * e, y - 1 * e, fundo=recorte)

    def casa(self, x, y, cor):
        self.forma([("M", x - 16, y - 1), ("L", x, y - 15), ("L", x + 16, y - 1), ("L", x + 11, y - 1),
                    ("L", x + 11, y + 14), ("L", x + 4, y + 14), ("L", x + 4, y + 4), ("L", x - 4, y + 4),
                    ("L", x - 4, y + 14), ("L", x - 11, y + 14), ("L", x - 11, y - 1)], fundo=cor)

    def info(self, x, y, fundo, marca="#ffffff", r=16):
        e = r / 16
        self.circulo(x, y, r, fundo=fundo)
        self.circulo(x, y - 7 * e, 2.6 * e, fundo=marca)
        self.ret(x - 2.3 * e, y - 2 * e, x + 2.3 * e, y + 9 * e, fundo=marca, raio=2 * e)

    def visto(self, x, y, fundo, r=16):
        e = r / 16
        self.circulo(x, y, r, fundo=fundo)
        self.linha([(x - 7 * e, y), (x - 2 * e, y + 5 * e), (x + 7 * e, y - 5 * e)], "#ffffff", 3.2 * e)

    def grade(self, x, y, cor):
        for dx in (-13, 2):
            for dy in (-13, 2):
                self.ret(x + dx, y + dy, x + dx + 11, y + dy + 11, fundo=cor, raio=2)

    def carrinho(self, x, y, cor, e=1.0):
        self.linha([(x - 16 * e, y - 13 * e), (x - 10 * e, y - 13 * e), (x - 5 * e, y + 6 * e),
                    (x + 11 * e, y + 6 * e)], cor, 3 * e)
        self.forma([("M", x - 8 * e, y - 8 * e), ("L", x + 15 * e, y - 8 * e), ("L", x + 11 * e, y + 1 * e),
                    ("L", x - 6 * e, y + 1 * e)], borda=cor, esp=3 * e)
        for dx in (-3, 9):
            self.circulo(x + dx * e, y + 13 * e, 3 * e, fundo=cor)


def abrir(app, tipo_inicial="magazan", modelo_capa_inicial="auto"):
    """Abre a janela. `app` é o módulo com a lógica de separação."""
    Interface(app, tipo_inicial, modelo_capa_inicial).raiz.mainloop()


class Interface:
    def __init__(self, app, tipo_inicial, modelo_capa_inicial):
        import tkinter as tk
        from tkinter import filedialog, font, messagebox

        self.tk, self.dialogo, self.aviso, self.app = tk, filedialog, messagebox, app
        if os.name == "nt":
            try:
                import ctypes
                # Faz a barra de tarefas usar o ícone do programa, e não o do Python.
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GrupoLider.AlteradosPDF")
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except (AttributeError, OSError):
                pass
        self.raiz = raiz = tk.Tk()
        raiz.title("Alterados PDF - Magazan e Supermercado")
        familias = set(font.families(raiz))
        self.fonte = next((f for f in ("Segoe UI", "Inter", "Open Sans", "DejaVu Sans") if f in familias),
                          "TkDefaultFont")

        larg_tela, alt_tela = raiz.winfo_screenwidth(), raiz.winfo_screenheight()
        larg, alt = round(larg_tela * FRACAO_LARGURA), round(alt_tela * FRACAO_ALTURA)
        raiz.geometry(f"{larg}x{alt}+{(larg_tela - larg) // 2}+{max(0, (alt_tela - alt) // 2 - 20)}")
        raiz.minsize(min(700, larg), min(520, alt))
        raiz.configure(bg=FUNDO)

        self.tela = tk.Canvas(raiz, bg=FUNDO, highlightthickness=0)
        self.tela.pack(fill="both", expand=True)
        self.s, self.ox, self.oy, self.direita = 1.0, 0, 0, 1381
        self.aba = tipo_inicial
        self.ocupado = None
        self.passo = 0.0
        self._redesenho = None

        self.arquivo_pdf = tk.StringVar()
        padrao = Path(__file__).resolve().parent.parent / "assets" / "CAPA_DE_ALTERACAO.ods"
        self.arquivo_capa = tk.StringVar(
            value=str(padrao if modelo_capa_inicial in (None, "auto") else modelo_capa_inicial))
        self.usar_capa = modelo_capa_inicial is not None
        self.abas = {
            tipo: {"pasta": tk.StringVar(), "status": MENSAGEM_INICIAL, "resultado": None,
                   "fila": queue.Queue(), "cancelar": threading.Event(), "concluido": False}
            for tipo in app.CONFIGURACOES
        }
        self.campos = {"pdf": self._campo(self.arquivo_pdf), "capa": self._campo(self.arquivo_capa)}
        for tipo, aba in self.abas.items():
            self.campos[tipo] = self._campo(aba["pasta"])

        self._icone_janela()
        self.tela.bind("<Configure>", lambda _e: self.agendar(60))
        raiz.protocol("WM_DELETE_WINDOW", self.fechar)
        raiz.after(100, self.receber)
        raiz.after(30, self.animar)

    # ---------------------------------------------------------------- desenho
    def _campo(self, variavel):
        campo = self.tk.Entry(self.tela, textvariable=variavel, relief="flat", bd=0, highlightthickness=0,
                              fg=TEXTO, bg=CARTAO, readonlybackground=CARTAO, insertbackground=TEXTO)
        campo.bind("<FocusOut>", lambda _e: variavel.get() or self.agendar())
        return campo

    def _icone_janela(self):
        assets = Path(__file__).resolve().parent.parent / "assets"
        try:
            self.icone = self.tk.PhotoImage(file=str(assets / "icone.png"))
            self.raiz.iconphoto(True, self.icone)
            if os.name == "nt":
                self.raiz.iconbitmap(default=str(assets / "icone.ico"))
        except self.tk.TclError:
            pass  # sem o arquivo de ícone, a janela abre com o padrão

    def agendar(self, atraso=1):
        if self._redesenho is not None:
            self.raiz.after_cancel(self._redesenho)
        self._redesenho = self.raiz.after(atraso, self.desenhar)

    def X(self, x):
        return (x + self.ox) * self.s

    def tom(self, cor):
        return _tingir(cor) if self.aba == "supermercado" else cor

    def Y(self, y):
        return (y + self.oy) * self.s

    def texto(self, x, y, conteudo, tam, cor=TEXTO, negrito=False, ancora="w", **opcoes):
        fonte = (self.fonte, -max(8, round(tam * self.s)), "bold" if negrito else "normal")
        return self.tela.create_text(self.X(x), self.Y(y), text=conteudo, font=fonte, fill=self.tom(cor),
                                     anchor=ancora, **opcoes)

    def area(self, x0, y0, x1, y1, comando):
        self.areas.append((x0, y0, x1, y1, comando))

    def desenhar(self):
        self._redesenho = None
        fitz = self.app.fitz
        larg = max(self.tela.winfo_width(), 200)
        alt = max(self.tela.winfo_height(), 200)
        sem_topo = alt / ALTURA < 0.75
        altura = ALTURA_SEM_TOPO if sem_topo else ALTURA
        self.s = s = min(larg / 1060, alt / altura)
        larg_base, alt_base = larg / s, alt / s
        lateral = LATERAL_COMPACTA if larg_base < 1200 else LATERAL
        desloca = lateral - LATERAL
        limite = larg_base - desloca - 21
        self.direita = min(limite, 1764)
        self.ox = desloca + (limite - self.direita) / 2
        self.oy = (alt_base - altura) / 2 - (ALTURA - altura)
        self.areas, self.textos = [], []
        with fitz.open() as doc:
            pagina = doc.new_page(width=larg_base, height=alt_base)
            p = Pintor(fitz, pagina, self.aba == "supermercado")
            self.pintar_fundo(p, larg_base, alt_base, lateral)
            p.ox, p.oy = self.ox, self.oy
            if not sem_topo:
                self.pintar_topo(p)
            self.pintar_pdf(p)
            self.pintar_abas(p)
            imagem = pagina.get_pixmap(matrix=fitz.Matrix(s, s), alpha=False).tobytes("png")
        self.fundo = self.tk.PhotoImage(data=imagem)
        self.tela.configure(bg=self.tom(FUNDO))
        foco = self.raiz.focus_get()
        self.tela.delete("all")
        self.tela.create_image(0, 0, image=self.fundo, anchor="nw")
        for escrever in self.textos:
            escrever()
        if foco is not None and str(foco).startswith(str(self.tela)):
            foco.focus_set()
        self.pintar_progresso()
        self.tela.bind("<Button-1>", self.clicar)
        self.tela.bind("<Motion>", self.mover)

    def T(self, *args, **opcoes):
        """Texto a escrever depois que a imagem de fundo for colocada."""
        self.textos.append(lambda: self.texto(*args, **opcoes))

    def pintar_fundo(self, p, larg, alt, lateral):
        compacta = lateral == LATERAL_COMPACTA
        p.ret(0, 0, larg, alt, fundo=FUNDO)
        p.forma([("M", larg * 0.55, 190), ("C", larg * 0.7, 40, larg * 0.85, 190, larg, 60),
                 ("L", larg, 0), ("L", larg * 0.72, 0)], fundo="#ffffff", opac=0.6)

        # Barra lateral com degradê e cantos arredondados à direita.
        faixas = 60
        for i in range(faixas):
            cor = _mistura("#0b4fae", "#052761", min(1, i / faixas * 2.2))
            p.ret(0, i * alt / faixas, lateral, alt, fundo=cor)
        r = 30 if compacta else 62
        k, w = r * 0.45, lateral
        p.forma([("M", w - r, -1), ("C", w - k, 0, w, k, w, r), ("L", w + 1, -1)], fundo=FUNDO)
        p.forma([("M", w, alt - r), ("C", w, alt - k, w - k, alt, w - r, alt), ("L", w + 1, alt + 1)],
                fundo=FUNDO)

        # Logo PDF (desenhado centrado em x = 121.5).
        p.ox = lateral / 2 - 121.5 if compacta else 0
        p.forma([("M", 88, 62), ("L", 138, 62), ("L", 163, 87), ("L", 163, 148), ("L", 88, 148)],
                fundo="#e8eefb")
        p.forma([("M", 138, 62), ("L", 138, 87), ("L", 163, 87)], fundo="#b9c8e8")
        p.ret(99, 80, 125, 86, fundo="#b9c8e8", raio=3)
        p.ret(99, 94, 150, 100, fundo="#b9c8e8", raio=3)
        p.ret(80, 108, 147, 145, fundo="#e01b24", raio=7)
        self.textos.append(lambda x=113.5 + p.ox: self._fixo(x, 127, "PDF", 23, "#ffffff"))
        if not compacta:
            self.textos.append(lambda: self._fixo(123, 179, "Alterados PDF", 27, "#ffffff"))
            self.textos.append(lambda: self._fixo(123, 209, "Magazan e Supermercado", 14.5,
                                                  "#ffffff", False))

        # Menu.
        p.ox = 0
        x0, x1, icone = (14, lateral - 14, lateral / 2) if compacta else (20, 221, 63)
        p.ret(x0, 287, x1, 356, fundo="#0b52c4", borda="#1d7cf0", raio=12, esp=2)
        p.casa(icone, 322, "#ffffff")
        p.info(icone, 395, "#d5def0", "#0a3274", 15)
        if not compacta:
            self.textos.append(lambda: self._fixo(96, 322, "Início", 17, "#ffffff", True, "w"))
            self.textos.append(lambda: self._fixo(96, 395, "Sobre", 17, "#d5def0", True, "w"))
        self.areas.append((x0 - self.ox, 371 - self.oy, x1 - self.ox, 420 - self.oy,
                           self.sobre))

        # Marca no rodapé.
        if compacta:
            p.carrinho(lateral / 2, alt - 100, "#ffffff", 1.4)
            self.textos.append(lambda: self._fixo(lateral / 2, alt - 58, "GRUPO", 16, "#ffffff"))
            self.textos.append(lambda: self._fixo(lateral / 2, alt - 38, "LÍDER", 16, "#ffffff"))
        else:
            p.carrinho(114, alt - 143, "#ffffff", 2.1)
            self.textos.append(lambda: self._fixo(118, alt - 88, "GRUPO LÍDER", 28, "#ffffff"))
            self.textos.append(lambda: self._fixo(118, alt - 58, "Tecnologia a seu favor", 13.5,
                                                  "#ffffff", False))

    def _fixo(self, x, y, conteudo, tam, cor, negrito=True, ancora="center"):
        """Texto da barra lateral, que não acompanha o deslocamento do conteúdo."""
        return self.texto(x - self.ox, y - self.oy, conteudo, tam, cor, negrito, ancora)

    def cartao(self, p, x0, y0, x1, y1, raio=18):
        p.sombra(x0, y0, x1, y1, raio)
        p.ret(x0, y0, x1, y1, fundo=CARTAO, borda="#e1e9f8", raio=raio)

    def numero(self, p, x, y, n, cor):
        p.ret(x, y, x + 36, y + 36, fundo=cor, raio=11)
        self.T(x + 18, y + 18, n, 20, "#ffffff", True, "center")

    def botao(self, p, x0, y0, x1, y1, rotulo, icone, comando, tema=None, ativo=True, tam=17):
        if tema:
            fundo = tema["cor"] if ativo else tema["desativada"]
            if ativo:
                p.sombra(x0, y0, x1, y1, 10, tema["cor"])
            p.ret(x0, y0, x1, y1, fundo=fundo, borda=tema["escura"] if ativo else fundo, raio=10)
            cor = "#ffffff"
        else:
            p.ret(x0, y0, x1, y1, fundo="#f2f5fc", borda=BORDA, raio=10)
            fundo, cor = "#f2f5fc", TEXTO if ativo else "#8b97b0"
        meio = (y0 + y1) / 2
        estreito = x1 - x0 < 210
        ix = x0 + 34 if estreito else x0 + 45
        if icone == "pasta":
            p.pasta(ix, meio, cor, 1.0, recorte=fundo)
        elif icone == "iniciar":
            p.forma([("M", ix - 6, meio - 11), ("L", ix + 12, meio), ("L", ix - 6, meio + 11)], fundo=cor)
        elif icone == "cancelar":
            ix = x0 + 36
            p.linha([(ix - 8, meio - 8), (ix + 8, meio + 8)], cor, 3)
            p.linha([(ix - 8, meio + 8), (ix + 8, meio - 8)], cor, 3)
        self.T(ix + (26 if icone == "cancelar" or estreito else 37), meio, rotulo, 16 if estreito else tam, cor, True)
        if ativo:
            self.area(x0, y0, x1, y1, comando)

    def campo(self, p, chave, x0, y0, x1, y1, variavel, dica, icone, habilitado=True, negrito=False):
        p.ret(x0, y0, x1, y1, fundo=CARTAO, borda=BORDA, raio=10)
        meio = (y0 + y1) / 2
        if icone == "pasta":
            p.pasta(x0 + 30, meio, "#33456e", 0.95, recorte=CARTAO)
        else:
            p.arquivo(x0 + 32, meio, "#33456e")
        entrada = self.campos[chave]
        inicio, largura = x0 + 62, x1 - x0 - 76

        def mostrar(focar=False):
            entrada.configure(font=(self.fonte, -max(8, round(17 * self.s)), "bold" if negrito else "normal"),
                              state="normal" if habilitado else "readonly", fg=self.tom(TEXTO),
                              bg=self.tom(CARTAO), readonlybackground=self.tom(CARTAO),
                              insertbackground=self.tom(TEXTO))
            self.tela.create_window(self.X(inicio), self.Y(meio), window=entrada, anchor="w",
                                    width=largura * self.s, height=(y1 - y0 - 8) * self.s)
            entrada.xview_moveto(1)
            if focar:
                entrada.focus_set()

        if variavel.get() or self.raiz.focus_get() is entrada:
            self.textos.append(mostrar)
        else:
            self.T(inicio, meio, dica, 17.5, APAGADO)
            if habilitado:
                self.area(x0, y0, x1, y1, lambda: mostrar(True))

    def pintar_topo(self, p):
        # Ícone do cabeçalho.
        azul = AZUL["cor"]
        p.forma([("M", 382, 107), ("L", 382, 134), ("C", 382, 138, 380, 140, 376, 140), ("L", 306, 140),
                 ("C", 301, 140, 298, 137, 298, 133), ("L", 298, 44), ("C", 298, 39, 301, 36, 306, 36),
                 ("L", 358, 36), ("L", 382, 59), ("L", 382, 70)], borda=azul, esp=5, fechar=False)
        p.linha([(358, 38), (358, 59), (380, 59)], azul, 4)
        for y, fim in ((58, 340), (76, 360), (94, 353), (112, 335)):
            p.linha([(313, y), (fim, y)], azul, 5.5)
        p.forma([("M", 348, 108), ("L", 385, 70), ("L", 396, 81), ("L", 359, 119), ("L", 345, 123)],
                fundo=azul)
        p.forma([("M", 389, 66), ("C", 397, 57, 410, 68, 402, 76), ("L", 400, 78), ("L", 387, 67)], fundo=azul)

        self.T(447, 66, "Departamentos em PDFs", 44, TITULO, True)
        self.T(448, 115, "Escolha o PDF geral e use a aba do grupo desejado.", 24, APAGADO)
        p.ret(448, 143, 562, 149, fundo=azul, raio=3)

    def pintar_pdf(self, p):
        azul, d = AZUL["cor"], self.direita
        self.cartao(p, 264, 174, d, 319)
        self.numero(p, 282, 194, "1", azul)
        self.T(333, 212, "PDF geral", 27, TITULO, True)
        livre = self.ocupado is None
        self.campo(p, "pdf", 282, 241, d - 258, 300, self.arquivo_pdf, "Selecione o PDF geral...", "arquivo", livre)
        self.botao(p, d - 242, 241, d - 21, 303, "Escolher PDF", "pasta", self.escolher_pdf, AZUL, livre, 18)

    def pintar_abas(self, p):
        tipo, aba = self.aba, self.abas[self.aba]
        tema = TEMAS[tipo]
        cor, livre, d = tema["cor"], self.ocupado is None, self.direita
        self.cartao(p, 264, 402, d, 1035)

        for chave, x0, x1, rotulo in (("magazan", 269, 543, "Alterados Magazan"),
                                      ("supermercado", 545, 870, "Alterados Supermercado")):
            ativa = chave == tipo
            fundo = TEMAS[chave]["cor"] if ativa else "#e6ecf9"
            p.forma([("M", x0, 404), ("L", x0, 358), ("C", x0, 347, x0 + 7, 340, x0 + 18, 340),
                     ("L", x1 - 18, 340), ("C", x1 - 7, 340, x1, 347, x1, 358), ("L", x1, 404)], fundo=fundo)
            tinta = "#ffffff" if ativa else TEXTO
            if chave == "magazan":
                p.grade(x0 + 44, 374, tinta)
            else:
                p.carrinho(x0 + 43, 373, tinta)
            self.T(x0 + 75, 375, rotulo, 18, tinta, True)
            self.area(x0, 340, x1, 404, lambda c=chave: self.trocar_aba(c))

        self.numero(p, 290, 431, "2", cor)
        titulo = "Departamentos 201 a 228" if tipo == "magazan" else "Departamentos do Supermercado"
        self.T(343, 447, titulo, 23, TITULO, True)
        self.T(343, 478, "Um PDF por departamento, seguindo o padrão do relatório.", 17, APAGADO)

        p.pasta(307, 525, cor, 1.05, recorte="#ffffff")
        self.T(338, 526, "Pasta de destino desta aba", 17, TITULO, True)
        self.campo(p, tipo, 291, 545, d - 237, 595, aba["pasta"], "Escolha a pasta de destino...", "pasta", livre)
        self.botao(p, d - 222, 543, d - 21, 596, "Escolher pasta", "pasta", self.escolher_pasta, tema, livre)

        if tipo == "magazan":
            ligada = self.usar_capa
            p.ret(283, 615, d - 18, 662, fundo=tema["suave"], raio=10)
            if ligada:
                p.info(319, 640, cor)
            else:
                p.circulo(319, 640, 14, borda=APAGADO, esp=3)
            self.T(351, 641, "Preencher a capa: coluna C com as páginas dos PDFs finais", 17, TITULO, True)
            self.T(d - 36, 641, "Ativado (clique para desligar)" if ligada else "Desligado (clique para ligar)",
                   14, APAGADO, False, "e")
            if livre:
                self.area(283, 615, d - 18, 662, self.alternar_capa)
            self.campo(p, "capa", 295, 665, d - 234, 716, self.arquivo_capa, "Selecione o modelo .ods...",
                       "arquivo", livre and ligada, True)
            self.botao(p, d - 219, 664, d - 21, 716, "Escolher capa", "pasta", self.escolher_capa, tema,
                       livre and ligada)
            p.ret(286, 732, d - 21, 795, fundo=tema["caixa"], raio=12)
            p.visto(326, 763, VERDE)
            self.T(369, 754, "Sem páginas: campo em branco. Páginas impressas: preenchimento manual.", 17)
            self.T(369, 776, "215-/266: conta a seção 266 do departamento 212.", 17)
        else:
            p.ret(286, 615, d - 21, 795, fundo=tema["caixa"], raio=12)
            p.visto(326, 670, cor)
            self.T(369, 659, "Somente os departamentos 100, 102, 103, 104, 110, 300 e 500.", 18, TITULO, True)
            self.T(369, 686, "A lista é fixa: nenhum outro código entra nesta aba.", 17)
            self.T(369, 746, "Gera PDFs e resumos. A capa de alteração é exclusiva do Magazan.", 17)
            p.info(326, 746, cor)

        p.ret(286, 799, d - 21, 863, fundo=tema["caixa"], raio=12)
        p.info(326, 831, cor)
        self.T(369, 821, "Identifica DEPARTAMENTO pelo cabeçalho e pelo código e nome.", 17)
        self.T(369, 843, "Gera somente os departamentos desta aba que tenham produtos no PDF.", 17)

        p.ret(291, 881, d - 23, 897, fundo="#d5ddf0", borda="#bcc7df", raio=8, esp=1)
        p.visto(304, 923, VERDE if tipo == "magazan" else cor, 11)
        self.textos.append(self._status)

        rodando = self.ocupado == tipo
        self.botao(p, 291, 954, 600, 1015, "Separar departamentos", "iniciar", self.iniciar, tema, livre)
        self.botao(p, 617, 954, 832, 1015, "Abrir pasta", "pasta", self.abrir_pasta,
                   ativo=bool(aba["resultado"]) and os.name == "nt")
        self.botao(p, d - 180, 954, d - 22, 1015, "Cancelar", "cancelar", aba["cancelar"].set, ativo=rodando)

    def _status(self):
        self.item_status = self.texto(332, 923, "", 17, TITULO, True)
        self.atualizar_status()

    def atualizar_status(self):
        mensagem = " ".join(self.abas[self.aba]["status"].split())
        limite = int((self.direita - 360) / 10)
        if len(mensagem) > limite:
            metade = (limite - 5) // 2
            mensagem = mensagem[:metade] + " ... " + mensagem[-metade:]
        self.tela.itemconfigure(self.item_status, text=mensagem)

    def pintar_progresso(self):
        self.tela.delete("progresso")
        fim = self.direita - 31
        if self.ocupado == self.aba:
            inicio = 299 + (self.passo % 1) * (fim - 129) - 170
            x0, x1 = max(299, inicio), min(fim, inicio + 170)
        elif self.abas[self.aba]["concluido"]:
            x0, x1 = 299, fim
        else:
            return
        if x1 > x0:
            self.tela.create_line(self.X(x0), self.Y(889), self.X(x1), self.Y(889), width=16 * self.s,
                                  capstyle="round", fill=TEMAS[self.aba]["cor"], tags="progresso")

    def animar(self):
        if self.ocupado == self.aba:
            self.passo += 0.012
            self.pintar_progresso()
        self.raiz.after(30, self.animar)

    # ---------------------------------------------------------------- eventos
    def _alvo(self, evento):
        x, y = evento.x / self.s - self.ox, evento.y / self.s - self.oy
        for x0, y0, x1, y1, comando in reversed(self.areas):
            if x0 <= x <= x1 and y0 <= y <= y1:
                return comando
        return None

    def mover(self, evento):
        self.tela.configure(cursor="hand2" if self._alvo(evento) else "")

    def clicar(self, evento):
        self.tela.focus_set()
        comando = self._alvo(evento)
        if comando:
            comando()

    def trocar_aba(self, tipo):
        self.aba = tipo
        self.agendar()

    def alternar_capa(self):
        self.usar_capa = not self.usar_capa
        self.agendar()

    def sobre(self):
        self.aviso.showinfo("Sobre", "Alterados PDF - Magazan e Supermercado\n\n"
                            "Separa o relatório geral de alterações de preços em um PDF por departamento.",
                            parent=self.raiz)

    def escolher_pdf(self):
        escolhido = self.dialogo.askopenfilename(title="Selecionar o PDF geral", filetypes=[("PDF", "*.pdf")])
        if escolhido:
            self.arquivo_pdf.set(escolhido)
            for tipo, aba in self.abas.items():
                if not aba["pasta"].get():
                    aba["pasta"].set(str(Path(escolhido).parent / self.app.CONFIGURACOES[tipo]["pasta"]))
            self.agendar()

    def escolher_pasta(self):
        tipo = self.aba
        escolhida = self.dialogo.askdirectory(title="Pasta para " + self.app.CONFIGURACOES[tipo]["titulo"])
        if escolhida:
            self.abas[tipo]["pasta"].set(escolhida)
            self.agendar()

    def escolher_capa(self):
        escolhido = self.dialogo.askopenfilename(title="Modelo da capa de alteração",
                                                 filetypes=[("Planilha LibreOffice", "*.ods")])
        if escolhido:
            self.arquivo_capa.set(escolhido)
            self.agendar()

    def anotar(self, tipo, mensagem):
        self.abas[tipo]["status"] = mensagem
        if tipo == self.aba:
            self.atualizar_status()

    def iniciar(self):
        tipo, aba = self.aba, self.abas[self.aba]
        if self.ocupado is not None:
            return
        pdf, destino = self.arquivo_pdf.get().strip(), aba["pasta"].get().strip()
        if not pdf or not destino:
            self.aviso.showwarning("Dados necessários", "Escolha o PDF geral e a pasta de destino.",
                                   parent=self.raiz)
            return
        capa = self.arquivo_capa.get().strip() if tipo == "magazan" and self.usar_capa else None
        if capa is not None and not capa:
            self.aviso.showwarning("Modelo da capa", "Selecione o modelo da capa em formato .ods.",
                                   parent=self.raiz)
            return
        self.ocupado, self.passo = tipo, 0.0
        aba.update(resultado=None, concluido=False)
        aba["cancelar"].clear()
        aba["status"] = "Analisando o PDF para " + self.app.CONFIGURACOES[tipo]["titulo"] + "..."
        self.agendar()

        def trabalho():
            fila = aba["fila"]
            try:
                r = self.app.separar(Path(pdf), Path(destino), lambda s: fila.put(("log", s)), aba["cancelar"],
                                     tipo=tipo, modelo_capa=capa)
                fila.put(("ok", r))
            except self.app.Cancelado as erro:
                fila.put(("cancelado", str(erro) or "Operação cancelada."))
            except Exception as erro:
                fila.put(("erro", str(erro)))

        threading.Thread(target=trabalho, daemon=True).start()

    def abrir_pasta(self):
        resultado = self.abas[self.aba]["resultado"]
        if resultado and os.name == "nt":
            try:
                os.startfile(resultado["pasta"])
            except OSError as erro:
                self.aviso.showerror("Abrir pasta", str(erro), parent=self.raiz)

    def receber(self):
        for tipo, aba in self.abas.items():
            while True:
                try:
                    evento, conteudo = aba["fila"].get_nowait()
                except queue.Empty:
                    break
                if evento == "log":
                    self.anotar(tipo, conteudo)
                    continue
                self.ocupado = None
                if evento == "ok":
                    self.concluir(tipo, conteudo)
                elif evento == "cancelado":
                    self.anotar(tipo, conteudo)
                    self.agendar()
                else:
                    self.anotar(tipo, "Erro: " + conteudo)
                    self.agendar()
                    print("Erro:", conteudo, file=sys.stderr)
                    self.aviso.showerror("Não foi possível concluir", conteudo, parent=self.raiz)
        self.raiz.after(100, self.receber)

    def concluir(self, tipo, r):
        self.abas[tipo].update(resultado=r, concluido=True)
        self.anotar(tipo, "Salvo em: " + r["pasta"])
        self.agendar()
        faltantes = ", ".join(map(str, r["ausentes"])) or "nenhum"
        capa = "Capa preenchida e salva junto dos PDFs.\n" if r["capa"] else ""
        self.aviso.showinfo(self.app.CONFIGURACOES[tipo]["titulo"] + " concluído",
                            f"{len(r['arquivos'])} PDFs gerados.\n"
                            f"{r['produtos']} linhas de produtos conferidas.\n" + capa + "\n"
                            f"Códigos desta aba sem produtos no PDF: {faltantes}.\n\n"
                            "Use Abrir pasta para acessar os arquivos.", parent=self.raiz)

    def fechar(self):
        ativo = self.ocupado
        if ativo is not None:
            self.abas[ativo]["cancelar"].set()
            self.anotar(ativo, "Cancelando... Aguarde a limpeza dos arquivos temporários e feche novamente.")
        else:
            self.raiz.destroy()
