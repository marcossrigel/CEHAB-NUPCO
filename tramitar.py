import time
from urllib.parse import urlsplit

from selenium import webdriver
from selenium.common.exceptions import (
    NoSuchWindowException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait


URL_MENU_EFISCO = "https://efisco.sefaz.pe.gov.br/sfi_com_sca/PRMontarMenuAcesso"
HOST_EFISCO = urlsplit(URL_MENU_EFISCO).hostname
LINK_SAIR = (By.LINK_TEXT, "Sair")


def selecionar_aba_autenticada(driver):
    abas = driver.window_handles
    try:
        aba_atual = driver.current_window_handle
    except NoSuchWindowException:
        aba_atual = None
    candidatas = ([aba_atual] if aba_atual in abas else []) + [
        aba for aba in abas if aba != aba_atual
    ]

    for aba in candidatas:
        try:
            driver.switch_to.window(aba)
            endereco = urlsplit(driver.current_url)
            if (
                endereco.scheme == "https"
                and endereco.hostname == HOST_EFISCO
                and driver.find_elements(*LINK_SAIR)
            ):
                return True
        except NoSuchWindowException:
            continue

    if aba_atual in driver.window_handles:
        driver.switch_to.window(aba_atual)
    return False


def tramitar(driver, wait):
    try:
        WebDriverWait(driver, 3).until(
            EC.element_to_be_clickable(
                (By.XPATH, '//*[@id="btt_ok"]')
            )
        ).click()

    except TimeoutException:
        pass


    wait.until(
        EC.element_to_be_clickable(
            (By.LINK_TEXT, "Cadastramento Individual")
        )
    ).click()

    # Preenchimento dos filtros

    # Situação do Processo: 1 - EM ELABORAÇÃO
    campo_situacao = wait.until(
        EC.element_to_be_clickable(
            (
                By.XPATH,
                '//*[@id="cdSituacaoPrestacaoConta"]'
            )
        )
    )

    Select(campo_situacao).select_by_visible_text(
        "1 - EM ELABORAÇÃO"
    )

    # Tipo de Despesa: 1 - NORMAL
    campo_tipo_despesa = wait.until(
        EC.element_to_be_clickable(
            (
                By.XPATH,
                '//*[@id="cdTipoDespesa"]'
            )
        )
    )

    Select(campo_tipo_despesa).select_by_visible_text(
        "1 - NORMAL"
    )

    # Ordenação: Crescente
    campo_ordenacao = wait.until(
        EC.presence_of_element_located(
            (
                By.XPATH,
                '//*[@id="tpOrdenacaoConsultaPC"]'
            )
        )
    )

    if not campo_ordenacao.is_selected():
        driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center'});",
            campo_ordenacao
        )

        wait.until(
            EC.element_to_be_clickable(
                (
                    By.XPATH,
                    '//*[@id="tpOrdenacaoConsultaPC"]'
                )
            )
        ).click()

    # Localizar

    botao_localizar = wait.until(
        EC.element_to_be_clickable(
            (
                By.XPATH,
                '//*[@id="btt_localizar"]'
            )
        )
    )

    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center'});",
        botao_localizar
    )

    botao_localizar.click()

    # Trata alerta da consulta

    try:
        WebDriverWait(driver, 3).until(
            EC.alert_is_present()
        )

        alerta = driver.switch_to.alert
        mensagem = alerta.text

        print(f"ℹ️ Mensagem do e-Fisco: {mensagem}")

        alerta.accept()

    except TimeoutException:
        pass


    # Aguarda a tabela de resultados

    try:
        wait.until(
            EC.presence_of_element_located(
                (
                    By.XPATH,
                    '//*[@id="chkSelecionarTodas"]'
                )
            )
        )

    except TimeoutException:
        print("A consulta não apresentou a tabela de PCs. Nenhuma tramitação enviada.")
        return 1


    # Localiza os checkboxes individuais

    # Procura checkboxes dentro da mesma tabela que contém
    # o checkbox geral chkSelecionarTodas.
    #
    # O translate permite encontrar:
    # type="checkbox", type="CHECKBOX", Checkbox etc.

    xpath_checkboxes_pcs = """
    //*[@id='chkSelecionarTodas']
    /ancestor::table[1]
    //input[
        translate(
            @type,
            'ABCDEFGHIJKLMNOPQRSTUVWXYZ',
            'abcdefghijklmnopqrstuvwxyz'
        ) = 'checkbox'
        and not(@id='chkSelecionarTodas')
    ]
    """

    checkboxes_encontrados = driver.find_elements(
        By.XPATH,
        xpath_checkboxes_pcs
    )

    checkboxes_pcs = [
        checkbox
        for checkbox in checkboxes_encontrados
        if checkbox.is_displayed() and checkbox.is_enabled()
    ]

    # Nenhum registro encontrado

    if not checkboxes_pcs:
        print("Nenhuma PC disponível para tramitação.")
        return 0


    # Seleciona até 20 pcs

    quantidade_selecionada = 0

    for checkbox in checkboxes_pcs[:20]:

        driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center'});",
            checkbox
        )

        if not checkbox.is_selected():
            driver.execute_script(
                "arguments[0].click();",
                checkbox
            )

        if checkbox.is_selected():
            quantidade_selecionada += 1


    if quantidade_selecionada == 0:
        print("Nenhuma PC conseguiu ser selecionada.")
        return 1

    print(f"PCs na consulta: {len(checkboxes_pcs)} | Selecionadas: {quantidade_selecionada}.")


    # Tramitar coletivo

    botao_tramitar_coletivo = wait.until(
        EC.element_to_be_clickable(
            (
                By.XPATH,
                '//*[@id="btt_tramite_coletivo_prestacao_conta"]'
            )
        )
    )

    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center'});",
        botao_tramitar_coletivo
    )

    botao_tramitar_coletivo.click()


    # Liberar tramitação

    botao_liberar = wait.until(
        EC.element_to_be_clickable(
            (
                By.XPATH,
                '//*[@id="btt_liberar_tramite_prestacao_conta"]'
            )
        )
    )

    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center'});",
        botao_liberar
    )

    botao_liberar.click()


    # Confirma o alerta

    wait.until(
        EC.alert_is_present()
    )

    alerta = driver.switch_to.alert


    alerta.accept()


    # Aguarda o resultado

    time.sleep(3)

    texto_resultado = driver.find_element(
        By.TAG_NAME,
        "body"
    ).text

    texto_resultado_minusculo = texto_resultado.lower()


    # Tramitação recusada

    if (
        "não foi possível tramitar" in texto_resultado_minusculo
        or "balancete inválido" in texto_resultado_minusculo
        or "ainda existe valor a comprovar" in texto_resultado_minusculo
    ):
        print("❌ O e-Fisco recusou uma ou mais PCs.")

        if "balancete inválido" in texto_resultado_minusculo:
            print("Motivo: balancete inválido.")

        if "ainda existe valor a comprovar" in texto_resultado_minusculo:
            print("Motivo: ainda existe valor a comprovar.")

        driver.save_screenshot(
            "erro_tramitacao.png"
        )

        try:
            wait.until(
                EC.element_to_be_clickable(
                    (
                        By.XPATH,
                        '//*[@id="btt_prosseguir"]'
                    )
                )
            ).click()

        except TimeoutException:
            pass

        return 1


    # Salvar documento


    xpath_botao_salvar = """
    //input[
        contains(
            translate(
                @value,
                'ABCDEFGHIJKLMNOPQRSTUVWXYZ',
                'abcdefghijklmnopqrstuvwxyz'
            ),
            'salvar'
        )
    ]
    """

    botao_salvar = WebDriverWait(driver, 600).until(
        EC.element_to_be_clickable((By.XPATH, xpath_botao_salvar)),
        message="O botão Salvar Documento não apareceu.",
    )

    botao_salvar.click()


    # Prosseguir

    WebDriverWait(driver, 600).until(
        EC.element_to_be_clickable(
            (
                By.XPATH,
                '//*[@id="btt_prosseguir"]'
            )
        ),
        message="O botão Prosseguir não apareceu após salvar o documento.",
    ).click()

    print("Tramitação concluída. Relatório solicitado ao eFisco.")
    return 0


def main():
    opcoes = Options()
    opcoes.add_experimental_option("debuggerAddress", "127.0.0.1:9222")

    try:
        driver = webdriver.Chrome(options=opcoes)
    except WebDriverException:
        print("Chrome NUPCO indisponível na porta 9222.")
        return 1

    try:
        if not selecionar_aba_autenticada(driver):
            print("Abra o eFisco no Chrome NUPCO e faça login antes de executar.")
            return 1

        wait = WebDriverWait(driver, 30)
        # Recomeça pelo menu na própria aba para evitar filtros de uma consulta anterior.
        if driver.current_url != URL_MENU_EFISCO:
            driver.get(URL_MENU_EFISCO)
        wait.until(
            EC.presence_of_element_located(LINK_SAIR),
            message="A sessão do eFisco não foi confirmada no menu.",
        )
        print("eFisco autenticado. Usando a aba já aberta.")
        return tramitar(driver, wait)
    except TimeoutException as erro:
        detalhe = erro.msg or "Uma etapa do eFisco não respondeu no prazo."
        print(f"{detalhe} Confira a tela antes de executar novamente.")
        return 1
    except WebDriverException:
        print("Falha ao interagir com o eFisco. Confira a tela antes de executar novamente.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
