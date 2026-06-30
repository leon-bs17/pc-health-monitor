import time  # Importa a biblioteca para controlar o tempo (pausas no loop)
import threading  # Importa para rodar processos em paralelo (segundo plano)
import traceback  # Importa para mostrar o erro completo (linha exata) no console
import shutil  # Usado para ler o disco (mais confiável que psutil.disk_usage no Windows)
import flet as ft  # Importa o Flet para criar a interface visual moderna
import psutil  # Importa a biblioteca que lê os dados do sistema operacional

def main(page: ft.Page):
    # --- CONFIGURAÇÕES DA JANELA PRINCIPAL ---
    page.title = "Gerenciador de Integridade do PC"  # Define o título da janela
    page.theme_mode = ft.ThemeMode.DARK  # Ativa o modo escuro automático do Flet
    page.window.width = 420  # Configura a largura da janela em pixels
    page.window.height = 550  # Configura a altura da janela em pixels
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER  # Centraliza os elementos na horizontal
    page.vertical_alignment = ft.MainAxisAlignment.CENTER  # Centraliza os elementos na vertical

    # --- CRIAÇÃO DOS ELEMENTOS VISUAIS (TEXTOS E BARRAS) ---
    cpu_label = ft.Text("Uso de CPU = 0%", size=18, weight=ft.FontWeight.BOLD)
    cpu_progress = ft.ProgressBar(value=0.0, width=300, color="cyan")

    ram_label = ft.Text("Uso de RAM = 0%", size=18, weight=ft.FontWeight.BOLD)
    ram_progress = ft.ProgressBar(value=0.0, width=300, color="purple")

    disk_label = ft.Text("Uso de Disco = 0%", size=18, weight=ft.FontWeight.BOLD)
    disk_progress = ft.ProgressBar(value=0.0, width=300, color="green")

    battery_label = ft.Text("Bateria: Detectando...", size=16)
    uptime_label = ft.Text("Tempo Ativo: Calculando...", size=16)

    # --- MONTAGEM DO LAYOUT NA TELA ---
    page.add(
        ft.Card(
            content=ft.Container(
                content=ft.Column(
                    [
                        ft.Text("PC HEALTH MONITOR", size=22, weight=ft.FontWeight.BOLD),
                        ft.Divider(),

                        cpu_label,
                        cpu_progress,
                        ft.Container(height=10),

                        ram_label,
                        ram_progress,
                        ft.Container(height=10),

                        disk_label,
                        disk_progress,

                        ft.Divider(),
                        battery_label,
                        uptime_label
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=20,
            )
        )
    )

    page.update()

    # --- FUNÇÃO DE SEGUNDO PLANO (ATUALIZAÇÃO EM TEMPO REAL) ---
    def update_stats():
        psutil.cpu_percent(interval=None)

        while True:
            # Cada métrica tem seu próprio try/except, assim uma falha
            # (ex: disco) não impede CPU e RAM de atualizarem normalmente.

            # 1. CPU
            try:
                cpu_percent = psutil.cpu_percent(interval=None)
                cpu_label.value = f"Uso de CPU: {cpu_percent}%"
                cpu_progress.value = cpu_percent / 100
            except Exception as e:
                print(f"[CPU] Erro: {e}")

            # 2. RAM
            try:
                ram_percent = psutil.virtual_memory().percent
                ram_label.value = f"Uso de RAM: {ram_percent}%"
                ram_progress.value = ram_percent / 100
            except Exception as e:
                print(f"[RAM] Erro: {e}")

            # 3. Disco
            # Usamos shutil.disk_usage em vez de psutil.disk_usage, pois nesta
            # instalação a extensão C do psutil (_pswindows/cext) está com bug
            # conhecido no Windows (SystemError: impossible<bad format char>).
            # shutil é nativo do Python e não tem essa dependência problemática.
            try:
                uso = shutil.disk_usage("C:\\")
                disk_percent = round((uso.used / uso.total) * 100, 1)
                disk_label.value = f"Uso de Disco: {disk_percent}%"
                disk_progress.value = disk_percent / 100
            except Exception as e:
                print(f"[DISCO] Erro: {e}")
                traceback.print_exc()

            # 4. Bateria
            try:
                battery = psutil.sensors_battery()
                if battery:
                    status_carga = "Carregando" if battery.power_plugged else "Descarregando"
                    battery_label.value = f"Bateria: {battery.percent}% ({status_carga})"
                else:
                    battery_label.value = "Bateria: Não detectada (Desktop)"
            except Exception as e:
                print(f"[BATERIA] Erro: {e}")

            # 5. Tempo Ativo (Uptime)
            try:
                total_segundos = int(time.time() - psutil.boot_time())
                horas = total_segundos // 3600
                minutos = (total_segundos % 3600) // 60
                segundos = total_segundos % 60
                uptime_label.value = f"Tempo Ativo: {horas:02d}:{minutos:02d}:{segundos:02d}"
            except Exception as e:
                print(f"[UPTIME] Erro: {e}")

            # 6. Atualiza a interface com os valores coletados
            try:
                page.update()
            except Exception as e:
                print(f"[PAGE.UPDATE] Erro: {e}")

            time.sleep(1)

    # --- INICIALIZAÇÃO DO PARALELISMO (THREAD) ---
    thread = threading.Thread(target=update_stats, daemon=True)
    thread.start()

# Execução limpa do app Flet
ft.app(target=main)