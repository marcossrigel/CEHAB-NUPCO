import logging
import gspread
import re
import sys
from collections import Counter
from datetime import datetime
from urllib.parse import urlparse
from selenium import webdriver
from selenium.common.exceptions import (
    InvalidSessionIdException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

logger = logging.getLogger(__name__)
SEPARADOR_REGISTRO = "=" * 56
LOGO_EFISCO = (By.XPATH, '//*[@id="efisco_logo"]')
FAVORITO_PRESTACAO = (
    By.XPATH, '//*[@id="favoritos_carrossel_itens"]/div/ul/li[1]/a'
)
BOTAO_PROSSEGUIR = (By.ID, "btt_prosseguir")
AVISO_TRANSACAO_EM_EXECUCAO = "O eFisco informou que a transação anterior ainda está em execução."

PLANILHA = "NUPCO - base de dados"
PADRAO_ABA_CADASTRO = re.compile(
    r"Cad\. mês ((?:0[1-9]|1[0-2])\.([1-9][0-9]{3}))"
)
PROCESSO_SEI = "0060900077.000814/2025-96"
DESCRICAO = "AUXILIO MORADIA COMPETENCIA AGOSTO/2025"
TIPO_DOCUMENTO = "78 - D - RELAÇÃO EXTERNA CARIMBADA P/ BANCO"
OPCAO_CONSULTA = (By.ID, "rdb_consulta")
BOTAO_INCLUIR = (By.ID, "btt_incluir")
BOTAO_CONFIRMAR = (By.ID, "btt_confirmar")
CAMPO_TIPO_DOCUMENTO = (By.ID, "CdTpDocumentoPrestacaoConta")
RESULTADO_PC = (By.XPATH, "//td[@class='campoformulario']/b/font")


def escolher_aba_cadastro(nomes, aba_anterior=None):
    print("\nSelecione a aba de cadastro")
    if sys.platform == "win32" and sys.stdin.isatty() and sys.stdout.isatty():
        import ctypes
        import msvcrt
        from ctypes import wintypes

        # Habilita o redesenho apenas das linhas do menu no console do Windows.
        console = ctypes.WinDLL("kernel32", use_last_error=True)
        console.GetConsoleMode.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        console.SetConsoleMode.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdout.fileno()))
        modo = wintypes.DWORD()
        if console.GetConsoleMode(handle, ctypes.byref(modo)) and console.SetConsoleMode(
            handle, modo.value | 0x0004
        ):
            try:
                return navegar_menu(nomes, aba_anterior, msvcrt.getwch)
            finally:
                console.SetConsoleMode(handle, modo.value)

    for numero, nome in enumerate(nomes, start=1):
        print(f"{numero}. {nome}")
    while True:
        resposta = input("Digite o número da aba ou 0 para sair: ").strip()
        if re.fullmatch(r"[0-9]{1,9}", resposta):
            numero = int(resposta)
            if numero == 0:
                return None
            if 1 <= numero <= len(nomes):
                return nomes[numero - 1]
        print("Escolha uma opção da lista.")


def navegar_menu(nomes, aba_anterior, ler_tecla):
    selecionada = nomes.index(aba_anterior) if aba_anterior in nomes else 0
    visiveis = min(8, len(nomes))
    inicio = max(0, selecionada - visiveis + 1)
    print("↑/↓ para navegar, Enter para selecionar, Esc para sair.")
    while True:
        for indice in range(inicio, inicio + visiveis):
            seta = "►" if indice == selecionada else " "
            print(f"\x1b[2K{seta} {nomes[indice]}")
        print(f"\x1b[2K{selecionada + 1}/{len(nomes)}", flush=True)
        while True:
            tecla = ler_tecla()
            if tecla == "\r":
                return nomes[selecionada]
            if tecla == "\x1b":
                return None
            if tecla == "\x03":
                raise KeyboardInterrupt
            if tecla in ("\x00", "\xe0"):
                direcao = ler_tecla()
                if direcao in ("H", "P"):
                    passo = -1 if direcao == "H" else 1
                    selecionada = (selecionada + passo) % len(nomes)
                    inicio = min(inicio, selecionada)
                    inicio = max(inicio, selecionada - visiveis + 1)
                    print(f"\x1b[{visiveis + 1}F", end="")
                    break


class RoboNUPCO:
    def __init__(self, planilha):
        self.planilha = planilha
        self.driver = None

    def executar_menu(self):
        aba_anterior = None
        while True:
            abas = {aba.title: aba for aba in self.planilha.worksheets()}
            cadastros = {
                nome: correspondencia
                for nome in abas
                if (correspondencia := PADRAO_ABA_CADASTRO.fullmatch(nome))
            }
            if not cadastros:
                print("Nenhuma aba de cadastro no formato Cad. mês MM.AAAA.")
                return
            nomes = sorted(
                cadastros, key=lambda nome: (cadastros[nome][2], cadastros[nome][1][:2])
            )
            nome = escolher_aba_cadastro(nomes, aba_anterior)
            if nome is None:
                return

            aba_anterior = nome
            competencia, self.exercicio_competencia = cadastros[nome].groups()
            nome_pcs = f"Pcs mês {competencia}"
            if nome_pcs not in abas:
                print(f"⛔ A aba {nome_pcs} é necessária para processar {nome}.")
                continue

            self.aba = abas[nome]
            self.aba_pcs = abas[nome_pcs]
            print(f"\nAba selecionada: {nome}")
            if not self.iniciar():
                return

    def ler_base_de_dados(self):
        dados = self.aba.get("A:E")
        cabecalhos = [
            "Ordem Bancária", "Número da Remessa", "Empenho", "Data da OB", "Status"
        ]
        if not dados or [valor.strip() for valor in dados[0][:5]] != cabecalhos:
            raise ValueError(f"Confira os cabeçalhos A:E da aba {self.aba.title}.")
        return dados[1:]

    def listar_ob_pendentes(self, registros):
        ordens_bancarias = [
            self.ler_documento_com_exercicio(celulas[0], "OB")
            if celulas else None
            for celulas in registros
        ]
        ocorrencias = Counter(ordens_bancarias)
        for numero_linha, (celulas, ordem_bancaria) in enumerate(
            zip(registros, ordens_bancarias), start=2
        ):
            valores = list(celulas[:5])
            valores += [""] * (5 - len(valores))
            status = valores[4].strip().casefold()
            if status == "x":
                logger.debug("Linha %s: OB %s com status X. Pulando.", numero_linha, valores[0])
                continue
            if status == "já cadastrado":
                logger.debug(f"⏭️ Linha {numero_linha}: OB {valores[0]} já cadastrada na planilha. Pulando.")
                continue
            if not any(valor.strip() for valor in valores):
                continue
            try:
                if ordem_bancaria is None:
                    raise ValueError(f"Ordem Bancária inválida na coluna A: {valores[0]!r}.")
                if ocorrencias[ordem_bancaria] > 1:
                    exercicio_ob, numero_ob = ordem_bancaria
                    raise ValueError(f"OB {exercicio_ob}OB{numero_ob.zfill(6)} duplicada na planilha.")
                yield self.preparar_linha(numero_linha, ordem_bancaria, valores)
            except ValueError as erro:
                yield {"Linha da planilha": numero_linha,
                       "Valores originais": valores,
                       "Erro de validacao": str(erro)}

    def preparar_linha(self, numero_linha, ordem_bancaria, valores):
        _, remessa, empenho, data_ob, _ = valores
        numero_remessa = self.normalizar_codigo_planilha(remessa, "RE")
        nota_empenho = self.ler_documento_com_exercicio(empenho, "NE")
        if numero_remessa is None:
            raise ValueError(f"Remessa inválida na coluna B: {remessa!r}.")
        if nota_empenho is None:
            raise ValueError(f"Empenho inválido na coluna C: {empenho!r}.")
        exercicio_ob, numero_ob = ordem_bancaria
        exercicio_empenho, numero_empenho = nota_empenho
        linha = {
            "Número da OB": numero_ob,
            "Exercício da OB": exercicio_ob,
            "Número da Remessa": numero_remessa,
            "Nota Empenho": numero_empenho,
            "Exercício do Empenho": exercicio_empenho,
            "Linha da planilha": numero_linha,
            "Valores originais": valores,
        }
        data = data_ob.strip()
        try:
            if re.fullmatch(r"[0-9]{7,8}", data):
                data = datetime.strptime(data.zfill(8), "%d%m%Y")
            elif re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", data):
                data = datetime.strptime(data, "%d/%m/%Y")
            else:
                raise ValueError("Formato de data inválido.")
        except ValueError as erro:
            raise ValueError(f"Linha {numero_linha}: Data da OB inválida.") from erro
        linha["Data da OB"] = data.strftime("%d%m%Y")
        return linha

    @staticmethod
    def normalizar_codigo_planilha(valor, prefixo):
        texto = str(valor).strip().upper()
        correspondencia = re.fullmatch(rf"(?:{prefixo})?([0-9]+)", texto)
        if correspondencia:
            return correspondencia.group(1).lstrip("0") or "0"
        return None

    def ler_documento_com_exercicio(self, valor, tipo):
        """Usa o exercício do código completo ou da competência para números avulsos."""
        texto = str(valor).strip().upper()
        codigo = re.fullmatch(rf"(?:([0-9]{{4}}){tipo})?([0-9]+)", texto)
        if codigo is None:
            return None
        exercicio, numero = codigo.groups()
        numero = numero.lstrip("0")
        if not numero:
            return None
        return exercicio or self.exercicio_competencia, numero

    def conferir_linha_cadastro(self, linha):
        numero_linha = linha["Linha da planilha"]
        linhas_atuais = self.aba.get(f"A{numero_linha}:E{numero_linha}")
        valores_atuais = list(linhas_atuais[0]) if linhas_atuais else []
        valores_atuais += [""] * (5 - len(valores_atuais))
        if valores_atuais != linha["Valores originais"]:
            raise ValueError(
                f"Linha {numero_linha} alterada desde a leitura. Confira a planilha antes de atualizar o status."
            )

    def marcar_como_cadastrado(self, linha):
        self.conferir_linha_cadastro(linha)
        self.aba.update(
            range_name=f"E{linha['Linha da planilha']}",
            values=[["Já Cadastrado"]],
            value_input_option="RAW",
        )

    def registrar_transacao_em_execucao(self, linha):
        self.conferir_linha_cadastro(linha)
        numero_linha = linha["Linha da planilha"]
        celula_x = {"userEnteredValue": {"stringValue": "X"}}
        ordem_bancaria = linha["Valores originais"][0]
        celula_ob = {"userEnteredValue": {"stringValue": ordem_bancaria}}
        self.planilha.batch_update({
            "requests": [
                {
                    "updateCells": {
                        "start": {
                            "sheetId": self.aba.id,
                            "rowIndex": numero_linha - 1,
                            "columnIndex": 4,
                        },
                        "rows": [{"values": [celula_x]}],
                        "fields": "userEnteredValue",
                    },
                },
                {
                    "appendCells": {
                        "sheetId": self.aba_pcs.id,
                        "rows": [{"values": [celula_x, celula_ob, celula_x, celula_x]}],
                        "fields": "userEnteredValue",
                    },
                },
            ],
        })
        print(f"✅ Registro {numero_linha:02d} marcado com X na aba de cadastro. "
              f"Linha X / {ordem_bancaria} / X / X gravada na aba de PCs.")

    def verificar_login_efisco(self, timeout=10):
        """Confere a sessão da aba selecionada sem iniciar login."""
        try:
            WebDriverWait(self.driver, timeout).until(
                EC.presence_of_element_located((By.ID, "a_usuario"))
            )
            print("✅ Usuário já autenticado no eFisco!")
            return True
        except (TimeoutException, WebDriverException):
            print("⛔ Aba do eFisco encontrada, mas a autenticação não foi confirmada.")
            return False

    def identificar_tela(self):
        """Reconhece a tela pelos textos do próprio eFisco, não pela URL."""
        try:
            titulo_janela = self.driver.title.lower()
            pagina = self.driver.page_source.lower()

            if (
                "executando verificação de segurança" in pagina
                or "just a moment" in titulo_janela
            ):
                return "VERIFICACAO"

            if titulo_janela.strip() == "mensagem ao usuário":
                texto = self.driver.find_element(By.TAG_NAME, "body").text
                mensagem = " ".join(texto.casefold().split())
                if (
                    "não foi possível executar essa transação novamente" in mensagem
                    and "ainda está em execução" in mensagem
                ):
                    return "TRANSACAO_EM_EXECUCAO"

            titulos = self.driver.find_elements(
                By.ID, "titulo_area_botoes_ferramentas"
            )
            if not titulos:
                return "DESCONHECIDA"

            titulo_area = " ".join(titulos[0].text.lower().split())
            if titulo_area == "inclusão de prestação de contas":
                return "INCLUSAO"
            if titulo_area == "cadastro de prestação de contas":
                return "CONSULTA"
            return "DESCONHECIDA"

        except WebDriverException as erro:
            logger.debug(f"⚠️ Tela indisponível: {type(erro).__name__}")
            return "INACESSIVEL"

    @staticmethod
    def normalizar_numero_documento(valor):
        """Compara códigos numéricos com/sem zeros à esquerda."""
        texto = str(valor).strip().replace(" ", "")
        if texto.endswith(".0") and texto[:-2].isdigit():
            texto = texto[:-2]
        if texto.isdecimal():
            return texto.lstrip("0") or "0"
        return texto.upper()

    def confirmar_dados_formulario_ob(self, linha):
        """Confere a OB e a NE presentes na inclusão, sem alterar a página."""
        if self.identificar_tela() != "INCLUSAO":
            print("⚠️ A tela atual não é a inclusão da OB.")
            return False
        try:
            ob_tela = self.driver.find_element(
                By.ID, "sqOrdemBancaria"
            ).get_attribute("value")
            ne_tela = self.driver.find_element(
                By.ID, "sqEmpenho"
            ).get_attribute("value")
            ob_planilha = linha["Número da OB"]
            ne_planilha = linha["Nota Empenho"]

            exercicio_ob_tela = Select(
                self.driver.find_element(By.ID, "dtAnoExercicioOB")
            ).first_selected_option.text.strip()
            exercicio_ne_tela = Select(
                self.driver.find_element(By.ID, "dtAnoExercicioEmpenho")
            ).first_selected_option.text.strip()
            ob_confere = (
                self.normalizar_numero_documento(ob_tela) == ob_planilha
                and exercicio_ob_tela == linha["Exercício da OB"]
            )
            ne_confere = (
                self.normalizar_numero_documento(ne_tela) == ne_planilha
                and exercicio_ne_tela == linha["Exercício do Empenho"]
            )
            logger.debug(f"🔎 OB na tela: {ob_tela!r}; na planilha: {ob_planilha!r}; confere: {ob_confere}")
            logger.debug(f"🔎 NE na tela: {ne_tela!r}; na planilha: {ne_planilha!r}; confere: {ne_confere}")
            return ob_confere and ne_confere
        except WebDriverException as erro:
            print(f"⛔ Erro na conferência da OB: {type(erro).__name__}")
            return False

    def ir_para_aba_efisco(self):
        """Seleciona uma aba já aberta do eFisco. Nunca cria abas ou navega URLs."""
        candidato = None

        try:
            abas = self.driver.window_handles
        except WebDriverException as erro:
            logger.exception("Falha ao listar as abas do Chrome.")
            print(f"⛔ Não foi possível listar as abas do Chrome ({type(erro).__name__}).")
            return False

        for aba in abas:
            try:
                self.driver.switch_to.window(aba)
                host = urlparse(self.driver.current_url).hostname
                if host != "efisco.sefaz.pe.gov.br":
                    continue

                if candidato is None:
                    candidato = aba

                # Prioriza a aba que já mostra uma sessão autenticada.
                if self.driver.find_elements(By.ID, "a_usuario"):
                    print("✅ Aba já aberta do eFisco localizada (autenticada).")
                    return True
            except WebDriverException:
                # Uma aba pode ser fechada enquanto percorremos o Chrome.
                continue

        if candidato is not None:
            try:
                self.driver.switch_to.window(candidato)
                print("✅ Aba do eFisco localizada. Conferindo autenticação...")
                return True
            except WebDriverException:
                pass

        print("⛔ Nenhuma aba do eFisco está aberta no Chrome NUPCO.")
        print("Execução encerrada, sem abrir uma nova aba.")
        return False

    def abrir_consulta_pelo_favorito(self):
        espera = WebDriverWait(self.driver, 60)
        espera.until(EC.element_to_be_clickable(FAVORITO_PRESTACAO)).click()
        espera.until(lambda _: self.identificar_tela() == "CONSULTA")

    def voltar_pela_home(self):
        """Abre a Home pela logo e confirma o retorno à consulta."""
        try:
            estado = self.identificar_tela()
            if estado in ("VERIFICACAO", "INACESSIVEL"):
                return False
            espera = WebDriverWait(self.driver, 15)
            try:
                espera.until(EC.element_to_be_clickable(LOGO_EFISCO)).click()
                self.abrir_consulta_pelo_favorito()
            except WebDriverException:
                if self.identificar_tela() != "TRANSACAO_EM_EXECUCAO":
                    raise
                espera.until(EC.element_to_be_clickable(BOTAO_PROSSEGUIR)).click()
                espera.until(lambda _: self.identificar_tela() != "TRANSACAO_EM_EXECUCAO")
                if self.identificar_tela() in ("VERIFICACAO", "INACESSIVEL"):
                    return False
                espera.until(EC.element_to_be_clickable(LOGO_EFISCO)).click()
                self.abrir_consulta_pelo_favorito()
        except WebDriverException as erro:
            logger.warning("Falha ao voltar à consulta pela Home: %s", type(erro).__name__)
            print("⛔ Não foi possível voltar à consulta pela Home do eFisco.")
            return False
        print("✅ Consulta reaberta pela Home do eFisco.")
        return True

    def motivo_recusa_efisco(self):
        """Identifica mensagens em que o eFisco recusou o cadastro da OB."""
        estado = self.identificar_tela()
        if estado == "TRANSACAO_EM_EXECUCAO":
            return AVISO_TRANSACAO_EM_EXECUCAO
        if estado in ("VERIFICACAO", "INACESSIVEL") or not self.driver.find_elements(*BOTAO_PROSSEGUIR):
            return None

        texto = self.driver.find_element(By.TAG_NAME, "body").text
        mensagem = " ".join(texto.replace("’", "'").replace("‘", "'").split())
        if re.search(
            r"""é obrigatório que a situação da ordem bancária seja ['"]?paga\b""",
            mensagem,
            re.IGNORECASE,
        ):
            return "O eFisco exige que a situação da OB seja PAGA."

        processo = re.search(
            r"o empenho e (?:a )?ordem bancária informados já existe(?:m)? "
            r"no processo (\d{4}PC\d+)\b",
            mensagem,
            re.IGNORECASE,
        )
        if processo:
            return f"OB já cadastrada no processo {processo.group(1).upper()}."
        return None

    def conectar(self):
        options = Options()
        options.debugger_address = "127.0.0.1:9222"
        self.driver = webdriver.Chrome(options=options)
        self.espera = WebDriverWait(self.driver, 60)

    def aguardar_tela_de_inclusao(self, _):
        estado = self.identificar_tela()
        if estado in ("INCLUSAO", "VERIFICACAO", "TRANSACAO_EM_EXECUCAO"):
            return estado
        return False

    def preencher_dados_da_ob(self, linha):
        driver = self.driver
        self.espera.until(EC.element_to_be_clickable((By.ID, "sqOrdemBancaria")))
        gestao = self.espera.until(EC.element_to_be_clickable((By.ID, "cdGestao")))
        Select(gestao).select_by_index(1)
        Select(driver.find_element(By.ID, "dtAnoExercicioOB")).select_by_visible_text(
            linha["Exercício da OB"]
        )
        driver.find_element(By.ID, "nuSei").send_keys(PROCESSO_SEI)
        observacao = driver.find_element(By.ID, "txObservacao")
        observacao.send_keys(DESCRICAO)
        driver.find_element(By.ID, "sqOrdemBancaria").send_keys(linha["Número da OB"])
        Select(driver.find_element(By.ID, "dtAnoExercicioEmpenho")).select_by_visible_text(
            linha["Exercício do Empenho"]
        )
        driver.find_element(By.ID, "sqEmpenho").send_keys(linha["Nota Empenho"])
        observacao.click()

    def aguardar_consulta_preenchida(self, driver):
        estado = self.identificar_tela()
        if estado in ("CONSULTA", "VERIFICACAO", "TRANSACAO_EM_EXECUCAO"):
            return estado
        if any(botao.is_displayed() for botao in driver.find_elements(*BOTAO_PROSSEGUIR)):
            return "AVISO"
        if estado == "INCLUSAO" and EC.element_to_be_clickable(OPCAO_CONSULTA)(driver):
            return estado
        return False

    def etapa_01_cadastramento(self, linha):
        estado = self.identificar_tela()
        if estado == "VERIFICACAO":
            estado = self.acompanhar_verificacao()

        if estado == "TRANSACAO_EM_EXECUCAO":
            return None
        if estado not in ("CONSULTA", "INCLUSAO"):
            self.abrir_consulta_pelo_favorito()
            estado = "CONSULTA"

        if estado == "CONSULTA":
            self.espera.until(EC.element_to_be_clickable(BOTAO_INCLUIR)).click()
            estado = self.espera.until(self.aguardar_tela_de_inclusao)
            if estado == "VERIFICACAO":
                estado = self.acompanhar_verificacao()
                if estado == "CONSULTA":
                    return "REINICIAR"
            if estado != "INCLUSAO":
                return None
            self.preencher_dados_da_ob(linha)
        elif not self.confirmar_dados_formulario_ob(linha):
            print("⛔ Inclusão aberta com OB ou empenho diferente da planilha.")
            return None

        estado = self.espera.until(self.aguardar_consulta_preenchida)
        if estado == "VERIFICACAO":
            estado = self.acompanhar_verificacao()
        if estado == "CONSULTA":
            return "REINICIAR"
        if estado == "INCLUSAO":
            return self.confirmar_dados_formulario_ob(linha)
        return None

    def etapa_02_continua_cadastro(self, linha):
        if not self.confirmar_dados_formulario_ob(linha):
            raise RuntimeError("A OB ou o empenho na tela não confere com a planilha.")

        self.espera.until(EC.element_to_be_clickable(OPCAO_CONSULTA)).click()
        self.espera.until(EC.element_to_be_clickable(BOTAO_INCLUIR)).click()

        driver = self.driver
        tipo_documento = self.espera.until(EC.element_to_be_clickable(CAMPO_TIPO_DOCUMENTO))
        Select(tipo_documento).select_by_visible_text(TIPO_DOCUMENTO)
        driver.find_element(By.ID, "dtDocPc").send_keys(linha["Data da OB"])
        driver.find_element(By.ID, "nuIdentificacao").send_keys(linha["Número da Remessa"])
        driver.find_element(By.ID, "txDescricao").send_keys(DESCRICAO)
        driver.find_element(By.ID, "txReferenciaPagina").send_keys(PROCESSO_SEI)
        driver.find_element(By.ID, "rdb_itemEmpenho[[*]]0").click()

        confirmar = self.espera.until(EC.element_to_be_clickable(BOTAO_CONFIRMAR))
        self.confirmacao_enviada = True
        confirmar.click()
        self.espera.until(EC.invisibility_of_element_located(CAMPO_TIPO_DOCUMENTO))
        self.espera.until(EC.presence_of_element_located(BOTAO_INCLUIR))
        self.espera.until(EC.element_to_be_clickable(BOTAO_CONFIRMAR)).click()

    def etapa_03_finalizar_cadastro(self, linha):
        prosseguir = self.espera.until(EC.element_to_be_clickable(BOTAO_PROSSEGUIR))
        if self.motivo_recusa_efisco():
            return False

        resultado = self.espera.until(EC.visibility_of_element_located(RESULTADO_PC))
        numero_pc = resultado.text.strip()
        if not re.fullmatch(r"[0-9]{4}PC[0-9]+", numero_pc):
            raise ValueError(f"Número de PC não confirmado: {numero_pc!r}")

        self.gravar_prestacao_na_planilha(
            linha, numero_pc, datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        )
        print(f"PC Gerada: {numero_pc}")
        prosseguir.click()
        self.marcar_como_cadastrado(linha)
        self.espera.until(EC.invisibility_of_element_located(RESULTADO_PC))
        return True

    def acompanhar_verificacao(self):
        print("⏳ Aguardando a liberação da verificação do eFisco.")

        def tela_liberada(_):
            estado = self.identificar_tela()
            return estado if estado in ("CONSULTA", "INCLUSAO", "TRANSACAO_EM_EXECUCAO") else False

        return WebDriverWait(self.driver, 180, poll_frequency=2).until(
            tela_liberada, "Tempo excedido durante a verificação do eFisco."
        )

    def gravar_prestacao_na_planilha(self, linha, numero_pc, data_hora):
        ob_original = linha["Valores originais"][0]
        # O apóstrofo força a OB a ser texto no Sheets e preserva os zeros.
        self.aba_pcs.append_row(
            [data_hora, f"'{ob_original}", numero_pc, "PENDENTE"],
            value_input_option="USER_ENTERED",
        )

    def registrar_pc_existente(self, linha, numero_pc):
        numero_ob = linha["Número da OB"]
        ordem_bancaria = (linha["Exercício da OB"], numero_ob)
        for valores in self.aba_pcs.get("B2:C"):
            if (
                len(valores) >= 2
                and self.ler_documento_com_exercicio(valores[0], "OB") == ordem_bancaria
                and valores[1].strip().upper() == numero_pc
            ):
                print(f"ℹ️ PC {numero_pc} da OB {numero_ob} já consta na aba de PCs.")
                return

        self.gravar_prestacao_na_planilha(linha, numero_pc, "X")
        print(f"✅ PC {numero_pc} da OB {numero_ob} registrada na aba de PCs como PENDENTE.")

    def iniciar(self):
        if self.driver is None:
            print("Conectando ao Chrome NUPCO já aberto na porta 9222...")
            try:
                self.conectar()
            except WebDriverException as erro:
                logger.exception("Falha ao conectar ao Chrome NUPCO.")
                print(f"⛔ Chrome NUPCO inacessível ({type(erro).__name__}).")
                return False

        logger.debug("Procurando aba do eFisco já aberta...")
        if not self.ir_para_aba_efisco():
            return

        logger.debug("Verificando login na aba existente...")
        if not self.verificar_login_efisco():
            print("⛔ Faça login manualmente na aba do eFisco antes de executar.")
            return
        try:
            aviso_anterior = self.motivo_recusa_efisco()
        except WebDriverException:
            logger.exception("Falha ao consultar a tela inicial do eFisco.")
            print("⛔ Não foi possível conferir a tela inicial do eFisco.")
            return
        if aviso_anterior:
            print(f"⚠️ Aviso pendente no eFisco. {aviso_anterior}")
            if not self.voltar_pela_home():
                return

        print("Lendo Google Sheets...")
        concluidas = 0
        ignoradas = []
        revisao = []
        lote_concluido = False
        try:
            registros = self.ler_base_de_dados()
            print(SEPARADOR_REGISTRO)
            for linha in self.listar_ob_pendentes(registros):
                numero = linha["Linha da planilha"]
                if "Erro de validacao" in linha:
                    motivo = linha["Erro de validacao"]
                else:
                    self.confirmacao_enviada = False
                    self.ultimo_erro = None
                    try:
                        if self.processar_ob(linha):
                            concluidas += 1
                            continue
                        recusa = self.motivo_recusa_efisco()
                        motivo = recusa or self.ultimo_erro or "Resultado da OB não confirmado."
                    except Exception as erro:
                        logger.exception("Falha no registro %s", numero)
                        motivo = f"{type(erro).__name__}: {str(erro).splitlines()[0] if str(erro) else ''}"
                    else:
                        pc_existente = re.fullmatch(
                            r"OB já cadastrada no processo ([0-9]{4}PC[0-9]+)\.",
                            recusa or "",
                        )
                        if pc_existente:
                            self.registrar_pc_existente(linha, pc_existente.group(1))
                            self.marcar_como_cadastrado(linha)
                            print(f"✅ Registro {numero:02d} marcado como Já Cadastrado na aba de cadastro.")
                        elif recusa == AVISO_TRANSACAO_EM_EXECUCAO:
                            self.registrar_transacao_em_execucao(linha)
                    if self.confirmacao_enviada:
                        revisao.append(numero)
                        ignoradas.append(numero)
                        print(f"⛔ Registro {numero:02d}. {motivo}")
                        print("Confira a OB no eFisco antes de rodar o lote novamente.")
                        break

                ignoradas.append(numero)
                print(f"⏭️ Registro {numero:02d} ignorado. {motivo}")
                logger.warning("Linha %s ignorada: %s", numero, motivo)
                if "Erro de validacao" not in linha:
                    if not self.voltar_pela_home():
                        print("⛔ Não é seguro continuar: consulta indisponível. Verifique a sessão ou a verificação de segurança.")
                        break
                print(SEPARADOR_REGISTRO)
            else:
                lote_concluido = True
                if not (concluidas or ignoradas):
                    print("✅ Nenhuma OB pendente na planilha.")
        except (ValueError, gspread.exceptions.GSpreadException) as erro:
            print(f"⛔ Falha geral na planilha: {erro}")

        print(f"Execução encerrada. OBs concluídas nesta execução: {concluidas}. Registros ignorados: {len(ignoradas)}.")
        if ignoradas:
            print("Linhas ignoradas: " + ", ".join(map(str, ignoradas)))
        if revisao:
            print("⚠️ Linhas que exigem conferência no eFisco antes de nova execução: " + ", ".join(map(str, revisao)))
        return lote_concluido

    def processar_ob(self, linha):
        numero_ob = linha["Número da OB"]
        codigo_ob = f"{linha['Exercício da OB']}OB{numero_ob.zfill(6)}"
        print(f"Registro {linha['Linha da planilha']:02d} | OB {codigo_ob}")
        try:
            for _ in range(4):
                resultado = self.etapa_01_cadastramento(linha)
                if resultado == "REINICIAR":
                    print("↻ Consulta reaberta antes da confirmação. Retomando a mesma OB.")
                    continue
                if resultado is not True:
                    return False
                self.etapa_02_continua_cadastro(linha)
                return self.etapa_03_finalizar_cadastro(linha)
            self.ultimo_erro = "Limite de retomadas da inclusão atingido."
            return False
        except WebDriverException as erro:
            logger.exception("Falha de navegação na OB %s.", numero_ob)
            if isinstance(erro, InvalidSessionIdException):
                self.ultimo_erro = "Sessão do Selenium com o Chrome perdida."
            else:
                self.ultimo_erro = str(erro).splitlines()[0].strip() if str(erro) else ""
                self.ultimo_erro = self.ultimo_erro.removeprefix("Message:").strip()
                self.ultimo_erro = self.ultimo_erro or type(erro).__name__
            return False
        finally:
            print(SEPARADOR_REGISTRO)

if __name__ == "__main__":
    logging.basicConfig(
        filename="cadastro_nupco.log",
        encoding="utf-8",
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    logger.setLevel(logging.DEBUG)
    try:
        print("Iniciando...")
        gc = gspread.service_account(filename="credenciais.json")
        robo = RoboNUPCO(gc.open(PLANILHA))
        robo.executar_menu()
    except (EOFError, KeyboardInterrupt):
        print("\nPrograma encerrado.")
    except (ValueError, OSError, gspread.exceptions.GSpreadException) as erro:
        logger.exception("Falha ao abrir a base do Google Sheets.")
        print(f"⛔ Falha ao abrir a base do Google Sheets: {erro}")
