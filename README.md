<div align="center">

# ◈ PC Monitor

**Monitor de desempenho para Windows, em um único arquivo Python.**
Sem dependências externas: só a biblioteca padrão.

![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Plataforma-Windows-0078D6?logo=windows&logoColor=white)
![Dependencies](https://img.shields.io/badge/Depend%C3%AAncias-nenhuma-31D69B)
![License](https://img.shields.io/badge/Licen%C3%A7a-MIT-9B5CFF)

</div>

---

## Sobre

O **PC Monitor** é um painel de monitoramento com tema escuro, feito com `tkinter` e chamadas diretas à API do Windows via `ctypes`. Ele acompanha CPU, memória, discos e rede em tempo real, traz um gerenciador de processos e avisa quando algum recurso passa do limite que você definir.

Todo o código está em um único arquivo (`pc_monitor.py`), então não há instalação: basta ter o Python e executar.

<!-- Adicione aqui capturas de tela do programa, por exemplo:
![Visão geral](docs/visao-geral.png)
-->

## Funcionalidades

### Visão geral
- Uso de **CPU**, **RAM**, **disco do sistema** e **rede**, com barras de progresso
- Gráfico de desempenho em tempo real (CPU e RAM) e gráfico de tráfego de rede
- Estatísticas da sessão: média e pico de CPU e RAM
- Top 8 processos por consumo de memória
- Tempo ligado (uptime), bateria e latência (ping) no cabeçalho

### Processos
- Lista completa de processos ativos
- Filtro por nome ou PID
- Ordenação por nome, PID ou memória (clique no cabeçalho)
- Opção de **agrupar por nome**, somando a memória das instâncias
- **Pausar** a atualização para analisar a lista com calma
- **Encerrar processo**, com confirmação e proteção dos processos essenciais do Windows
- Exportação da lista para **CSV**

### Discos e rede
- Todas as unidades (locais, removíveis e de rede) com espaço usado e livre
- Velocidade atual de download e upload
- Total recebido e enviado desde que o programa abriu
- Gráfico de latência (ping)

### Sistema
- Nome do computador, usuário, versão do Windows e arquitetura
- Nome real do processador, núcleos lógicos e RAM total
- Data de inicialização, uptime e estado da bateria
- **Relatório** do sistema que pode ser copiado ou salvo em `.txt`

### Alertas e configurações
- Limites configuráveis para CPU, RAM e disco
- Alerta visual (cartão vermelho e aviso na barra lateral) e sonoro
- Histórico de alertas
- Intervalo de atualização ajustável e opção de manter a janela sempre no topo
- Exportação do histórico da última hora em **CSV** (compatível com Excel em português)
- Configurações salvas automaticamente

## Requisitos

- **Windows 10 ou 11**
- **Python 3.8 ou superior** (com `tkinter`, que já vem na instalação padrão do Python para Windows)

Nenhum pacote adicional é necessário.

## Como usar

```bash
# 1. Clone o repositório
git clone https://github.com/SEU-USUARIO/pc-monitor.git
cd pc-monitor

# 2. Execute
python pc_monitor.py
```

> Para encerrar processos de outros usuários ou de serviços do sistema, execute o programa como **administrador**.

### Gerar um executável (.exe)

Se quiser um programa que rode sem o Python instalado:

```bash
pip install pyinstaller
pyinstaller --onefile --noconsole --name PCMonitor pc_monitor.py
```

O executável será criado na pasta `dist/`.

## Configuração

As preferências são salvas em `~/.pc_monitor_settings.json` (na pasta do seu usuário). Você pode editá-las pela tela **Alertas e config.** ou diretamente no arquivo:

| Opção           | Padrão  | Descrição                                       |
|-----------------|---------|-------------------------------------------------|
| `interval`      | `1000`  | Intervalo de atualização em milissegundos (500 a 5000) |
| `cpu_alert`     | `90`    | Limite de alerta da CPU (%)                     |
| `ram_alert`     | `90`    | Limite de alerta da RAM (%)                     |
| `disk_alert`    | `90`    | Limite de alerta do disco (%)                   |
| `always_on_top` | `false` | Mantém a janela sempre acima das outras         |
| `sound`         | `true`  | Emite som quando um alerta é disparado          |

Um alerta só é disparado após **3 leituras seguidas** acima do limite, e o mesmo alerta não se repete antes de **60 segundos**.

## Como funciona

| Recurso            | Fonte dos dados                                              |
|--------------------|--------------------------------------------------------------|
| CPU                | `GetSystemTimes` (kernel32)                                  |
| Memória            | `GlobalMemoryStatusEx` (kernel32)                            |
| Discos             | `GetLogicalDrives` e `shutil.disk_usage`                     |
| Rede               | `GetIfTable` (iphlpapi), com tratamento de contadores de 32 bits |
| Bateria e uptime   | `GetSystemPowerStatus` e `GetTickCount64` (kernel32)         |
| Nome do processador| Registro do Windows (`winreg`)                               |
| Processos          | Comando `tasklist`                                           |
| Latência           | Comando `ping` para `8.8.8.8`                                |

A coleta de processos, discos e ping roda em uma thread separada para que a interface nunca trave.

## Limitações conhecidas

- Funciona **apenas no Windows**.
- A memória de cada processo é o valor de "uso de memória" do `tasklist` (conjunto de trabalho), o mesmo exibido por ele.
- O uso de CPU por processo, a temperatura e a GPU ainda não são monitorados, pois exigiriam bibliotecas externas.
- O ping usa o servidor `8.8.8.8`; se a sua rede bloquear ICMP, a latência aparecerá como "sem resposta".

## Ideias para o futuro

- [ ] Uso de CPU por processo
- [ ] Temperatura e uso da GPU
- [ ] Ícone na bandeja do sistema
- [ ] Temas de cores alternativos
- [ ] Gráficos com histórico maior

## Contribuindo

Contribuições são bem-vindas!

1. Faça um fork do projeto
2. Crie uma branch: `git checkout -b minha-melhoria`
3. Faça o commit: `git commit -m "Adiciona minha melhoria"`
4. Envie: `git push origin minha-melhoria`
5. Abra um Pull Request

## Licença

Distribuído sob a licença **MIT**. Consulte o arquivo `LICENSE` para mais detalhes.

---

<div align="center">

**PC MONITOR** · Cyber Tech

</div>
