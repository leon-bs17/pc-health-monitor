"""
Monitor de PC - Flet + psutil + Assistente de Hardware (Groq)
Mostra CPU, RAM, Disco e Rede em tempo real, com:
- Barras de progresso que mudam de cor (verde/amarelo/vermelho)
- Gráfico de histórico da CPU
- Lista dos processos que mais consomem CPU
- Um assistente de chat (via API da Groq) que responde perguntas sobre
  hardware em geral e recomenda coisas com base na CPU, RAM e placa-mãe
  detectadas na máquina do usuário.

Dependências: flet, flet_charts, psutil, requests
    pip install flet flet_charts psutil requests

Para o assistente funcionar, você precisa de uma chave da API da Groq
(gratuita em https://console.groq.com/keys). Você pode:
  - definir a variável de ambiente GROQ_API_KEY antes de rodar o app, OU
  - colar a chave no campo "Chave da API Groq" dentro do app.
Funciona igual em Windows, Linux e macOS.
"""

import os
import platform
import shutil
import subprocess
import time
from collections import deque

import flet as ft
import flet_charts as fch
import psutil
import requests


# ---------- Configurações gerais ----------
HISTORY_SIZE = 30          # quantos pontos guardar no gráfico de CPU
UPDATE_INTERVAL = 1.5      # segundos entre atualizações
TOP_PROCESS_COUNT = 5      # quantos processos mostrar no ranking

# ---------- Configurações do assistente (Groq) ----------
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.3-70b-versatile"
MAX_MENSAGENS_HISTORICO = 10  # limite de mensagens guardadas no contexto do chat


def cor_por_uso(valor: float) -> str:
    """Retorna uma cor conforme o percentual de uso (0-100)."""
    if valor < 50:
        return "#00E5FF"  # Ciano Neon
    elif valor < 80:
        return "#FF9100"  # Laranja Neon
    return "#FF1744"      # Vermelho/Rosa Neon


def formatar_bytes(valor_bytes: float) -> str:
    """Converte bytes para uma unidade legível (KB, MB, GB)."""
    for unidade in ["B", "KB", "MB", "GB", "TB"]:
        if valor_bytes < 1024:
            return f"{valor_bytes:.1f} {unidade}"
        valor_bytes /= 1024
    return f"{valor_bytes:.1f} PB"


def card_metrica(titulo: str, icone) -> tuple[ft.Container, ft.Text, ft.ProgressBar]:
    """Cria um card padrão com título, valor e barra de progresso."""
    texto_valor = ft.Text("0%", size=28, weight=ft.FontWeight.W_700, color="#FFFFFF")
    barra = ft.ProgressBar(value=0, height=6, color="#00E5FF", bgcolor="#161B2B")

    conteudo = ft.Column(
        [
            ft.Row(
                [
                    ft.Icon(icone, size=18, color="#00E5FF"),
                    ft.Text(titulo, size=13, weight=ft.FontWeight.W_600, color="#94A3B8")
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN
            ),
            ft.Container(height=4),
            texto_valor,
            ft.Container(height=2),
            barra,
        ],
        spacing=4,
    )

    container = ft.Container(
        content=conteudo,
        padding=20,
        border_radius=16,
        bgcolor="#0F1322",
        border=ft.Border.all(1, "#1B2236"),
        shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.with_opacity(0.15, ft.Colors.BLACK)),
        col={"sm": 12, "md": 6, "lg": 3},
    )
    return container, texto_valor, barra


# ============================================================
#  Detecção de hardware (CPU, RAM, placa-mãe)
# ============================================================

def _ler_arquivo(caminho: str) -> str:
    """Lê um arquivo texto e devolve o conteúdo, ou string vazia se falhar."""
    try:
        with open(caminho, "r") as arquivo:
            return arquivo.read().strip()
    except Exception:
        return ""


def detectar_placa_mae() -> str:
    """Tenta identificar fabricante/modelo da placa-mãe em cada SO."""
    sistema = platform.system()
    try:
        if sistema == "Windows":
            saida = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_BaseBoard | "
                    "Select-Object Manufacturer, Product | "
                    "Format-Table -HideTableHeaders",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            linhas = [linha.strip() for linha in saida.stdout.splitlines() if linha.strip()]
            if linhas:
                return " ".join(linhas)
            return "não detectada"

        elif sistema == "Linux":
            # Primeira tentativa: /sys/devices (não precisa de root)
            fabricante = _ler_arquivo("/sys/devices/virtual/dmi/id/board_vendor")
            modelo = _ler_arquivo("/sys/devices/virtual/dmi/id/board_name")
            resultado = f"{fabricante} {modelo}".strip()
            if resultado:
                return resultado

            # Fallback: dmidecode (pode precisar de sudo; falha silenciosamente
            # se o comando não existir ou não tiver permissão)
            try:
                saida_dmi = subprocess.run(
                    ["dmidecode", "-t", "2"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                for linha in saida_dmi.stdout.splitlines():
                    if "Manufacturer:" in linha or "Product Name:" in linha:
                        partes = [p.strip() for p in linha.split(":", 1) if p.strip()]
                        if len(partes) == 2:
                            resultado = (resultado + " " + partes[1]).strip()
                if resultado:
                    return resultado
            except (FileNotFoundError, subprocess.TimeoutExpired, PermissionError):
                pass

            return "não detectada (execute com sudo para usar dmidecode)"

        elif sistema == "Darwin":
            saida = subprocess.run(
                ["system_profiler", "SPHardwareDataType"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            for linha in saida.stdout.splitlines():
                if "Model Identifier" in linha or "Model Name" in linha:
                    return linha.strip()
            return "Mac (modelo não identificado)"

    except Exception:
        pass

    return "não detectada"


def detectar_cpu() -> dict:
    """Coleta nome, núcleos e frequência da CPU."""
    info = {
        "nome": platform.processor() or platform.machine() or "desconhecida",
        "nucleos_fisicos": psutil.cpu_count(logical=False),
        "nucleos_logicos": psutil.cpu_count(logical=True),
    }

    sistema = platform.system()
    if sistema == "Windows":
        try:
            saida = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            nome_real = saida.stdout.strip()
            if nome_real:
                info["nome"] = nome_real
        except Exception:
            pass

    frequencia = psutil.cpu_freq()
    if frequencia:
        info["frequencia_max_mhz"] = round(frequencia.max, 0)

    # No Linux, /proc/cpuinfo costuma dar um nome bem mais descritivo
    if platform.system() == "Linux":
        conteudo = _ler_arquivo("/proc/cpuinfo")
        for linha in conteudo.splitlines():
            if "model name" in linha:
                info["nome"] = linha.split(":", 1)[1].strip()
                break

    return info


def detectar_ram() -> dict:
    """Coleta o total de memória RAM instalada."""
    memoria = psutil.virtual_memory()
    return {"total_gb": round(memoria.total / (1024 ** 3), 1)}


def coletar_specs_hardware() -> dict:
    """Junta todas as informações de hardware detectadas na máquina."""
    return {
        "sistema_operacional": f"{platform.system()} {platform.release()}",
        "placa_mae": detectar_placa_mae(),
        "cpu": detectar_cpu(),
        "ram": detectar_ram(),
    }


# ============================================================
#  Assistente de Hardware (Groq)
# ============================================================

def montar_prompt_sistema(specs: dict) -> str:
    """Monta o prompt de sistema com as specs reais do usuário, para que
    o assistente dê recomendações personalizadas em vez de genéricas."""
    cpu = specs.get("cpu", {})
    ram = specs.get("ram", {})

    frequencia = (
        f", até {cpu.get('frequencia_max_mhz')} MHz"
        if cpu.get("frequencia_max_mhz")
        else ""
    )

    return (
        "Você é um assistente especialista em hardware de computadores "
        "(CPU, placa-mãe, RAM, armazenamento, GPU, etc). Responda sempre em "
        "português do Brasil, de forma clara, objetiva e sem enrolação. "
        "Quando o usuário perguntar algo como 'o que é melhor para mim', "
        "'devo fazer upgrade de quê', ou qualquer pergunta que dependa do "
        "hardware dele, use OBRIGATORIAMENTE as especificações reais abaixo "
        "para personalizar a resposta, em vez de dar uma resposta genérica.\n\n"
        "Especificações detectadas no computador do usuário:\n"
        f"- Sistema operacional: {specs.get('sistema_operacional', 'desconhecido')}\n"
        f"- Placa-mãe: {specs.get('placa_mae', 'desconhecida')}\n"
        f"- CPU: {cpu.get('nome', 'desconhecida')} "
        f"({cpu.get('nucleos_fisicos', '?')} núcleos físicos / "
        f"{cpu.get('nucleos_logicos', '?')} lógicos{frequencia})\n"
        f"- RAM total: {ram.get('total_gb', '?')} GB\n\n"
        "Se alguma informação não foi detectada corretamente, avise o "
        "usuário e peça para ele confirmar o dado manualmente antes de dar "
        "uma recomendação de compra."
    )


def perguntar_ao_groq(pergunta: str, specs: dict, api_key: str, historico: list) -> str:
    """Envia a pergunta do usuário para a API da Groq, junto com o
    contexto de hardware e o histórico recente da conversa."""
    mensagens = [{"role": "system", "content": montar_prompt_sistema(specs)}]
    mensagens.extend(historico)
    mensagens.append({"role": "user", "content": pergunta})

    resposta = requests.post(
        GROQ_API_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": GROQ_MODEL,
            "messages": mensagens,
            "temperature": 0.5,
            "max_tokens": 700,
        },
        timeout=30,
    )
    resposta.raise_for_status()
    dados = resposta.json()
    return dados["choices"][0]["message"]["content"]


def main(page: ft.Page):
    page.title = "Monitor de PC"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#080B10"
    page.padding = 24
    page.window.width = 950
    page.window.height = 800
    page.window.icon = "icon.png"
    page.scroll = ft.ScrollMode.AUTO

    # Aplicar fonte moderna Outfit
    page.fonts = {
        "Outfit": "https://github.com/google/fonts/raw/main/ofl/outfit/Outfit%5Bwght%5D.ttf"
    }
    page.theme = ft.Theme(font_family="Outfit")

    # ----- Cards principais -----
    card_cpu, texto_cpu, barra_cpu = card_metrica("CPU", ft.Icons.MEMORY)
    card_ram, texto_ram, barra_ram = card_metrica("Memória RAM", ft.Icons.STORAGE)
    card_disco, texto_disco, barra_disco = card_metrica("Disco", ft.Icons.SD_STORAGE)

    # ----- Card de rede (não usa barra, usa dois valores) -----
    texto_upload = ft.Text("0 KB/s", size=14, weight=ft.FontWeight.W_600, color="#FFFFFF")
    texto_download = ft.Text("0 KB/s", size=14, weight=ft.FontWeight.W_600, color="#FFFFFF")
    card_rede = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Icon(ft.Icons.WIFI, size=18, color="#00E5FF"),
                        ft.Text("Rede", size=13, weight=ft.FontWeight.W_600, color="#94A3B8")
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN
                ),
                ft.Container(height=4),
                ft.Row(
                    [
                        ft.Row([ft.Icon(ft.Icons.UPLOAD, size=14, color="#1F8EFA"), ft.Text("Upload:", size=12, color="#94A3B8")]),
                        texto_upload
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN
                ),
                ft.Row(
                    [
                        ft.Row([ft.Icon(ft.Icons.DOWNLOAD, size=14, color="#00E5FF"), ft.Text("Download:", size=12, color="#94A3B8")]),
                        texto_download
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN
                ),
            ],
            spacing=4,
        ),
        padding=20,
        border_radius=16,
        bgcolor="#0F1322",
        border=ft.Border.all(1, "#1B2236"),
        shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.with_opacity(0.15, ft.Colors.BLACK)),
        col={"sm": 12, "md": 6, "lg": 3},
    )

    # ----- Gráfico de histórico da CPU -----
    historico_cpu = deque([0] * HISTORY_SIZE, maxlen=HISTORY_SIZE)

    grafico_cpu = fch.LineChart(
        data_series=[
            fch.LineChartData(
                points=[fch.LineChartDataPoint(i, v) for i, v in enumerate(historico_cpu)],
                stroke_width=3,
                color="#00E5FF",  # Ciano Neon
                curved=True,
                rounded_stroke_cap=True,
                below_line=True,
                below_line_gradient=ft.LinearGradient(
                    begin=ft.alignment.Alignment(0, -1),
                    end=ft.alignment.Alignment(0, 1),
                    colors=[
                        ft.Colors.with_opacity(0.15, "#00E5FF"),
                        ft.Colors.with_opacity(0.0, "#00E5FF"),
                    ]
                )
            )
        ],
        min_y=0,
        max_y=100,
        min_x=0,
        max_x=HISTORY_SIZE - 1,
        expand=True,
        height=180,
    )

    container_grafico = ft.Container(
        content=ft.Column(
            [
                ft.Text("Histórico de CPU (últimos segundos)", size=13, weight=ft.FontWeight.W_600, color="#94A3B8"),
                grafico_cpu,
            ]
        ),
        padding=20,
        border_radius=16,
        bgcolor="#0F1322",
        border=ft.Border.all(1, "#1B2236"),
        shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.with_opacity(0.15, ft.Colors.BLACK)),
        margin=ft.Margin.only(top=16, bottom=16),
    )

    # ----- Lista de top processos -----
    lista_processos = ft.Column(spacing=6)
    container_processos = ft.Container(
        content=ft.Column(
            [
                ft.Text(f"Top {TOP_PROCESS_COUNT} Processos (CPU)", size=13, weight=ft.FontWeight.W_600, color="#94A3B8"),
                ft.Container(height=4),
                lista_processos,
            ]
        ),
        padding=20,
        border_radius=16,
        bgcolor="#0F1322",
        border=ft.Border.all(1, "#1B2236"),
        shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.with_opacity(0.15, ft.Colors.BLACK)),
    )

    # ============================================================
    #  Seção do Assistente de Hardware (Groq)
    # ============================================================
    specs_hardware: dict = {}       # preenchido em segundo plano, logo abaixo
    historico_chat: list = []       # contexto da conversa enviado à API

    campo_pergunta_ref = ft.Ref[ft.TextField]()

    ARQUIVO_CHAVE = os.path.expanduser("~/.groq_api_key")

    def ler_chave_salva():
        try:
            if os.path.exists(ARQUIVO_CHAVE):
                with open(ARQUIVO_CHAVE, "r") as f:
                    return f.read().strip()
        except Exception:
            pass
        return ""

    def salvar_chave(chave: str):
        try:
            with open(ARQUIVO_CHAVE, "w") as f:
                f.write(chave)
        except Exception as e:
            print(f"Erro ao salvar chave: {e}")

    def confirmar_api_key(e):
        """Salva a chave e dá feedback visual. Funciona tanto no botão quanto
        no Enter do campo, por isso não tenta mover o foco sozinho."""
        chave = (campo_api_key.value or "").strip()
        if chave:
            salvar_chave(chave)
            adicionar_mensagem("Sistema", "✅ Chave da API salva permanentemente no seu computador.", ft.Colors.GREEN)
        else:
            adicionar_mensagem("Sistema", "⚠️ O campo da chave está vazio.", ft.Colors.AMBER)
        page.update()

    chave_salva = ler_chave_salva() or os.environ.get("GROQ_API_KEY", "")

    campo_api_key = ft.TextField(
        label="Chave da API Groq (GROQ_API_KEY)",
        password=True,
        can_reveal_password=True,
        value=chave_salva,
        expand=True,
        dense=True,
        border_radius=10,
        border_color="#1B2236",
        focused_border_color="#1F8EFA",
        cursor_color="#1F8EFA",
        label_style=ft.TextStyle(color="#94A3B8"),
        on_submit=confirmar_api_key,
    )

    botao_salvar_key = ft.ElevatedButton(
        "Confirmar Chave",
        icon=ft.Icons.KEY,
        on_click=confirmar_api_key,
        tooltip="Clique para salvar e validar a chave",
        bgcolor="#1F8EFA",
        color="#FFFFFF",
    )

    texto_specs = ft.Text("Detectando hardware...", size=12, italic=True, color="#94A3B8")

    coluna_mensagens = ft.Column(spacing=8, scroll=ft.ScrollMode.AUTO, height=260)

    indicador_carregando = ft.ProgressRing(width=16, height=16, visible=False)

    campo_pergunta = ft.TextField(
        ref=campo_pergunta_ref,
        label="Pergunte algo sobre seu hardware (ex: 'devo trocar minha RAM?')",
        expand=True,
        dense=True,
        border_radius=10,
        border_color="#1B2236",
        focused_border_color="#00E5FF",
        cursor_color="#00E5FF",
        label_style=ft.TextStyle(color="#94A3B8"),
        on_submit=lambda e: enviar_pergunta(e),
    )

    def adicionar_mensagem(remetente: str, texto: str, cor: str):
        # Mapeia as bolhas de chat para cores e estilos mais modernos e distintos
        if remetente == "Você":
            bg_color = ft.Colors.with_opacity(0.1, "#1F8EFA")
            border_color = "#1F8EFA"
            text_color = "#E2E8F0"
        elif remetente == "Assistente de Hardware":
            bg_color = ft.Colors.with_opacity(0.1, "#00E5FF")
            border_color = "#00E5FF"
            text_color = "#E2E8F0"
        else: # Sistema
            bg_color = "#161B2B"
            border_color = "#1B2236"
            text_color = "#94A3B8"

        coluna_mensagens.controls.append(
            ft.Container(
                content=ft.Column(
                    [
                        ft.Text(remetente, size=10, weight=ft.FontWeight.W_700, color=cor),
                        ft.Text(texto, size=13, selectable=True, color=text_color),
                    ],
                    spacing=3,
                ),
                padding=12,
                border_radius=12,
                bgcolor=bg_color,
                border=ft.Border.all(1, border_color),
                margin=ft.margin.only(bottom=2),
            )
        )
        page.update()
        # Rola o chat para baixo automaticamente ao receber nova mensagem.
        # Usamos delta (deslocamento relativo grande) em vez de offset=-1,
        # pois offset=-1 não significa "fim" no Flet e pode lançar exceção.
        try:
            coluna_mensagens.scroll_to(delta=99999, duration=300)
        except Exception:
            pass

    def enviar_pergunta(e):
        pergunta = (campo_pergunta.value or "").strip()
        if not pergunta:
            return

        api_key = (campo_api_key.value or "").strip()
        if not api_key:
            adicionar_mensagem(
                "Sistema",
                "⚠️ Cole sua chave da API Groq no campo acima antes de perguntar "
                "(crie uma gratuitamente em console.groq.com/keys).",
                ft.Colors.RED,
            )
            return

        campo_pergunta.value = ""
        adicionar_mensagem("Você", pergunta, ft.Colors.BLUE)
        indicador_carregando.visible = True
        page.update()

        def tarefa_pergunta():
            try:
                resposta = perguntar_ao_groq(pergunta, specs_hardware, api_key, historico_chat)
                historico_chat.append({"role": "user", "content": pergunta})
                historico_chat.append({"role": "assistant", "content": resposta})
                # mantém o histórico enxuto para não estourar o contexto da API
                if len(historico_chat) > MAX_MENSAGENS_HISTORICO:
                    del historico_chat[: len(historico_chat) - MAX_MENSAGENS_HISTORICO]
                adicionar_mensagem("Assistente de Hardware", resposta, ft.Colors.GREEN)
            except requests.exceptions.HTTPError as erro:
                detalhe = ""
                try:
                    detalhe = erro.response.json().get("error", {}).get("message", "")
                except Exception:
                    pass
                adicionar_mensagem(
                    "Sistema",
                    f"⚠️ Erro na API Groq (status {erro.response.status_code}). {detalhe}",
                    ft.Colors.RED,
                )
            except requests.exceptions.RequestException as erro:
                adicionar_mensagem("Sistema", f"⚠️ Falha de conexão com a Groq: {erro}", ft.Colors.RED)
            except Exception as erro:
                adicionar_mensagem("Sistema", f"⚠️ Erro inesperado: {type(erro).__name__}: {erro}", ft.Colors.RED)
            finally:
                indicador_carregando.visible = False
                page.update()

        page.run_thread(tarefa_pergunta)

    botao_enviar = ft.IconButton(
        icon=ft.Icons.SEND,
        icon_color="#00E5FF",
        tooltip="Enviar",
        on_click=enviar_pergunta
    )

    container_assistente = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Icon(ft.Icons.SMART_TOY_OUTLINED, size=18, color="#00E5FF"),
                        ft.Text("Assistente de Hardware (Groq)", size=13, weight=ft.FontWeight.W_600, color="#94A3B8"),
                    ],
                    alignment=ft.MainAxisAlignment.START,
                ),
                ft.Row([campo_api_key, botao_salvar_key], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=10),
                texto_specs,
                coluna_mensagens,
                ft.Row([campo_pergunta, indicador_carregando, botao_enviar], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ],
            spacing=12,
        ),
        padding=20,
        border_radius=16,
        bgcolor="#0F1322",
        border=ft.Border.all(1, "#1B2236"),
        shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.with_opacity(0.15, ft.Colors.BLACK)),
        margin=ft.Margin.only(top=16, bottom=16),
    )

    page.add(
        ft.Row(
            [
                ft.Image(src="icon.png", width=36, height=36, border_radius=8),
                ft.Text("Monitor de PC", size=24, weight=ft.FontWeight.W_800, color="#FFFFFF"),
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=10,
        ),
        ft.Container(height=10),
        ft.ResponsiveRow([card_cpu, card_ram, card_disco, card_rede]),
        container_grafico,
        container_processos,
        container_assistente,
    )
    # Garante que a interface apareça ANTES de começar qualquer cálculo pesado.
    # Se a tela ficasse em branco antes, geralmente é porque algo quebrava
    # entre o início do main() e este ponto - agora o page.update() explícito
    # e o page.add() acontecem primeiro, e qualquer erro depois disso é
    # capturado e exibido em vez de travar tudo silenciosamente.
    page.update()

    # ----- Detecção de hardware em segundo plano -----
    # A detecção da placa-mãe pode chamar comandos externos (powershell,
    # system_profiler) que demoram um pouco, então isso roda numa thread
    # separada para não atrasar a primeira tela do app.
    def detectar_hardware_em_segundo_plano():
        try:
            specs_hardware.update(coletar_specs_hardware())
        except Exception as erro:
            specs_hardware.update(
                {
                    "sistema_operacional": "erro ao detectar",
                    "placa_mae": "erro ao detectar",
                    "cpu": {},
                    "ram": {},
                }
            )
            print(f"[erro ao detectar hardware] {type(erro).__name__}: {erro}")

        cpu = specs_hardware.get("cpu", {})
        ram = specs_hardware.get("ram", {})
        texto_specs.value = (
            f"Detectado: {cpu.get('nome', '?')} | "
            f"{ram.get('total_gb', '?')} GB RAM | "
            f"Placa-mãe: {specs_hardware.get('placa_mae', '?')}"
        )
        page.update()

    page.run_thread(detectar_hardware_em_segundo_plano)

    # ----- Estado para cálculo de velocidade de rede -----
    contador_rede_anterior = psutil.net_io_counters()
    tempo_anterior = time.time()

    def atualizar_dados():
        nonlocal contador_rede_anterior, tempo_anterior

        # CPU
        uso_cpu = psutil.cpu_percent()
        texto_cpu.value = f"{uso_cpu:.0f}%"
        barra_cpu.value = uso_cpu / 100
        barra_cpu.color = cor_por_uso(uso_cpu)

        historico_cpu.append(uso_cpu)
        grafico_cpu.data_series[0].points = [
            fch.LineChartDataPoint(i, v) for i, v in enumerate(historico_cpu)
        ]

        # RAM
        ram = psutil.virtual_memory()
        texto_ram.value = f"{ram.percent:.0f}%"
        barra_ram.value = ram.percent / 100
        barra_ram.color = cor_por_uso(ram.percent)

        # Disco (usando shutil em vez de psutil: evita um bug conhecido do
        # psutil.disk_usage no Windows com Python 3.12 - "impossible<bad format char>")
        caminho_disco = "C:\\" if platform.system() == "Windows" else "/"
        uso_disco = shutil.disk_usage(caminho_disco)
        percentual_disco = (uso_disco.used / uso_disco.total) * 100
        texto_disco.value = f"{percentual_disco:.0f}%"
        barra_disco.value = percentual_disco / 100
        barra_disco.color = cor_por_uso(percentual_disco)

        # Rede (calcula velocidade = diferença de bytes / tempo)
        contador_atual = psutil.net_io_counters()
        agora = time.time()
        intervalo = agora - tempo_anterior if agora != tempo_anterior else 1

        velocidade_upload = (contador_atual.bytes_sent - contador_rede_anterior.bytes_sent) / intervalo
        velocidade_download = (contador_atual.bytes_recv - contador_rede_anterior.bytes_recv) / intervalo

        texto_upload.value = f"{formatar_bytes(velocidade_upload)}/s"
        texto_download.value = f"{formatar_bytes(velocidade_download)}/s"

        contador_rede_anterior = contador_atual
        tempo_anterior = agora

        # Top processos por uso de CPU
        processos = []
        for proc in psutil.process_iter(["name", "cpu_percent"]):
            try:
                processos.append(proc.info)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        top = sorted(processos, key=lambda p: p["cpu_percent"] or 0, reverse=True)[:TOP_PROCESS_COUNT]
        lista_processos.controls = [
            ft.Container(
                content=ft.Row(
                    [
                        ft.Row([
                            ft.Icon(ft.Icons.SUBDIRECTORY_ARROW_RIGHT_ROUNDED, size=14, color="#1F8EFA"),
                            ft.Text(p["name"] or "desconhecido", size=13, weight=ft.FontWeight.W_500, color="#E2E8F0"),
                        ]),
                        ft.Text(
                            f"{(p['cpu_percent'] or 0):.1f}%",
                            size=13,
                            weight=ft.FontWeight.W_700,
                            color=cor_por_uso(p['cpu_percent'] or 0)
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN
                ),
                padding=ft.padding.only(left=8, right=8, top=6, bottom=6),
                bgcolor="#161B2B",
                border_radius=8,
            )
            for p in top
        ]

        page.update()

    # ----- Loop de atualização rodando em background -----
    # Rodar numa thread separada evita que qualquer travamento no cálculo
    # (ex: psutil.process_iter demorando) trave a interface, e o try/except
    # garante que um erro pontual não derrube o app inteiro - ele só é
    # impresso no terminal e o loop continua na próxima iteração.
    def loop_atualizacao():
        while True:
            try:
                atualizar_dados()
            except Exception as e:
                print(f"[erro ao atualizar] {type(e).__name__}: {e}")
            time.sleep(UPDATE_INTERVAL)

    page.run_thread(loop_atualizacao)


if __name__ == "__main__":
    ft.app(target=main)