import time

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


URL = "https://efisco.sefaz.pe.gov.br/sfi_com_sca/PRMontarMenuAcesso"


# =====================================================
# CONFIGURAÇÃO DO CHROME
# =====================================================

chrome_options = Options()

chrome_options.add_experimental_option(
    "debuggerAddress",
    "127.0.0.1:9222"
)

driver = webdriver.Chrome(options=chrome_options)
wait = WebDriverWait(driver, 30)


# =====================================================
# ABRE O e-FISCO
# =====================================================

driver.switch_to.new_window("tab")
driver.get(URL)


# =====================================================
# VERIFICA LOGIN
# =====================================================

try:
    wait.until(
        EC.presence_of_element_located(
            (By.LINK_TEXT, "Sair")
        )
    )

    print("✅ Usuário logado.")

except TimeoutException:
    print("❌ Usuário não está logado.")
    print("Faça o login no e-Fisco e execute novamente.")
    raise SystemExit


# =====================================================
# ENTRA NO CADASTRAMENTO INDIVIDUAL
# =====================================================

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

print("✅ Cadastro de Prestação de Contas aberto.")


# =====================================================
# PREENCHIMENTO DOS FILTROS
# =====================================================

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

print("✅ Situação selecionada: 1 - EM ELABORAÇÃO.")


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

print("✅ Tipo de despesa selecionado: 1 - NORMAL.")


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

print("✅ Ordenação crescente selecionada.")


# =====================================================
# LOCALIZAR
# =====================================================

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

print("🔎 Consulta realizada.")


# =====================================================
# TRATA ALERTA DA CONSULTA
# =====================================================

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


# =====================================================
# AGUARDA A TABELA DE RESULTADOS
# =====================================================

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
    print("ℹ️ A tabela de resultados não foi apresentada.")
    print("Nenhuma PC foi tramitada.")
    raise SystemExit


# =====================================================
# LOCALIZA OS CHECKBOXES INDIVIDUAIS
# =====================================================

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

print(
    f"🔎 PCs disponíveis para seleção: "
    f"{len(checkboxes_pcs)}"
)


# =====================================================
# NENHUM REGISTRO ENCONTRADO
# =====================================================

if not checkboxes_pcs:
    print("ℹ️ Nenhum registro encontrado para tramitação.")
    print("Execução finalizada sem alterar nenhuma PC.")
    raise SystemExit


# =====================================================
# SELECIONA ATÉ 20 PCS
# =====================================================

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


print(
    f"✅ {quantidade_selecionada} "
    f"PC(s) selecionada(s)."
)

if quantidade_selecionada == 0:
    print("❌ Nenhuma PC conseguiu ser selecionada.")
    print("Execução interrompida.")
    raise SystemExit


# =====================================================
# TRAMITAR COLETIVO
# =====================================================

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

print("✅ Tramitar Coletivo acionado.")


# =====================================================
# LIBERAR TRAMITAÇÃO
# =====================================================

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

print("✅ Botão Liberar acionado.")


# =====================================================
# CONFIRMA O ALERTA
# =====================================================

wait.until(
    EC.alert_is_present()
)

alerta = driver.switch_to.alert

print(f"ℹ️ Confirmação do e-Fisco: {alerta.text}")

alerta.accept()

print("✅ Tramitação confirmada.")


# =====================================================
# AGUARDA O RESULTADO
# =====================================================

time.sleep(3)

texto_resultado = driver.find_element(
    By.TAG_NAME,
    "body"
).text

texto_resultado_minusculo = texto_resultado.lower()


# =====================================================
# TRAMITAÇÃO RECUSADA
# =====================================================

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

    print("Execução encerrada para evitar repetição.")
    raise SystemExit


# =====================================================
# SALVAR DOCUMENTO
# =====================================================

print("✅ Tramitação aceita.")
print("Aguardando o botão Salvar Documento...")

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
    EC.element_to_be_clickable(
        (
            By.XPATH,
            xpath_botao_salvar
        )
    )
)

botao_salvar.click()

print("✅ Documento salvo.")


# =====================================================
# PROSSEGUIR
# =====================================================

WebDriverWait(driver, 600).until(
    EC.element_to_be_clickable(
        (
            By.XPATH,
            '//*[@id="btt_prosseguir"]'
        )
    )
).click()

print("✅ Processo concluído.")
