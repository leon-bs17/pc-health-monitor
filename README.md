# 🖥️ PC Health Monitor

Um monitor de integridade do sistema em tempo real, desenvolvido em Python com interface gráfica moderna usando o framework **Flet**.

## 📸 Preview

> Janela compacta com tema escuro exibindo uso de CPU, RAM, Disco, Bateria e Uptime em tempo real.

## ⚙️ Funcionalidades

- **CPU** — Exibe o percentual de uso do processador em tempo real
- **RAM** — Exibe o percentual de uso da memória RAM
- **Disco (C:)** — Exibe o percentual de uso do disco principal
- **Bateria** — Detecta o nível e o status de carga (Carregando / Descarregando / Desktop)
- **Uptime** — Exibe há quanto tempo o PC está ligado no formato `HH:MM:SS`

Todas as métricas são atualizadas a cada **1 segundo** em uma thread paralela, sem travar a interface.

## 🛠️ Tecnologias Utilizadas

| Biblioteca | Função |
|---|---|
| `flet` | Interface gráfica moderna (framework Python/Flutter) |
| `psutil` | Leitura de métricas do sistema operacional |
| `shutil` | Leitura de uso de disco (contorno de bug do psutil no Windows) |
| `threading` | Atualização em tempo real sem bloquear a UI |

## 🚀 Como Executar

### Pré-requisitos

Certifique-se de ter o Python 3.8+ instalado.

### Instalação das dependências

```bash
pip install flet psutil
```

### Executando o projeto

```bash
python painel.py
```

## 📦 Gerando o Executável (.exe)

O projeto já inclui um arquivo `painel.spec` configurado para o **PyInstaller**.

```bash
pip install pyinstaller
pyinstaller painel.spec
```

O executável será gerado na pasta `dist/`.

## 📁 Estrutura do Projeto

```
projetogit/
├── painel.py       # Código principal da aplicação
├── painel.spec     # Configuração do PyInstaller para gerar o .exe
├── .gitignore      # Arquivos ignorados pelo Git
└── README.md       # Este arquivo
```

## 📄 Licença

Este projeto está sob a licença MIT. Sinta-se livre para usar, modificar e distribuir.
