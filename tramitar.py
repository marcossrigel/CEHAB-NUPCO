import time;

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select
from selenium.webdriver.common.alert import Alert
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support import expected_conditions as EC

URL = "https://efisco.sefaz.pe.gov.br/sfi_com_sca/PRMontarMenuAcesso"

# ===== FILTROS =====
valor_min = "35000"
valor_max = "35000"

ano_empenho = "2025"
ano_ob = "2025"

primeira_ob = "49782"
ultima_ob = "43800"

data_inicio = "01082025"
data_fim = "31082025"

# ===== CONFIGURAÇÃO DO CHROME =====
chrome_options = Options()
chrome_options.add_experimental_option(
    "debuggerAddress",
    "127.0.0.1:9222"
)

driver = webdriver.Chrome(options=chrome_options)

# ===== ABRE UMA NOVA ABA =====
driver.switch_to.new_window("tab")

# ===== ACESSA O e-FISCO =====
driver.get(URL)

# ===== VERIFICA LOGIN =====
try:
    WebDriverWait(driver, 10).until(
        EC.presence_of_element_located((By.LINK_TEXT, "Sair"))
    )

    print("Usuário logado")

except TimeoutException:
    print("Usuário não está logado")
    driver.quit()
    exit()

# =====================================================
# ENTRA NO CADASTRAMENTO INDIVIDUAL
# =====================================================

# Algumas sessões exibem o botão OK e outras entram direto.

try:
    WebDriverWait(driver, 3).until(
        EC.element_to_be_clickable((By.ID, "btt_ok"))
    ).click()
except TimeoutException:
    pass

WebDriverWait(driver, 20).until(
    EC.element_to_be_clickable(
        (By.LINK_TEXT, "Cadastramento Individual")
    )
).click()

print("Cadastro Individual aberto.")

# =====================================================
# PREENCHIMENTO DOS FILTROS
# =====================================================

Select(
    WebDriverWait(driver, 20).until(
        EC.element_to_be_clickable((By.ID, "dtAnoExercicioCTB"))
    )
).select_by_visible_text("2026")

driver.find_element(By.ID, "vlOBInicio").send_keys(valor_min)
driver.find_element(By.ID, "vlOBFim").send_keys(valor_max)

#driver.find_element(By.ID, "dtEmissaoOBInicio").send_keys(data_inicio)
#driver.find_element(By.ID, "dtEmissaoOBFim").send_keys(data_fim)

#driver.find_element(By.ID, "sqOrdemBancaria").send_keys(primeira_ob)
#driver.find_element(By.ID, "sqOrdemBancariaFim").send_keys(ultima_ob)

Select(
    driver.find_element(By.ID, "cdTipoDespesa")
).select_by_visible_text("1 - NORMAL")

Select(
    driver.find_element(By.ID, "cdSituacaoPrestacaoConta")
).select_by_visible_text("1 - EM ELABORAÇÃO")

Select(
    driver.find_element(By.ID, "dtAnoExercicioEmpenho")
).select_by_visible_text(ano_empenho)

Select(
    driver.find_element(By.ID, "dtAnoExercicioOB")
).select_by_visible_text(ano_ob)

Select(
    driver.find_element(By.ID, "nmAtributoOrdenacaoConsultaPC")
).select_by_visible_text("Número da OB")

WebDriverWait(driver, 20).until(
    EC.element_to_be_clickable((By.ID, "tpOrdenacaoConsultaPC"))
).click()

print("Filtros preenchidos.")

# =====================================================
# LOCALIZAR
# =====================================================

driver.find_element(By.ID, "btt_localizar").click()

# Fecha o alerta caso apareça
try:
    WebDriverWait(driver, 5).until(EC.alert_is_present())
    driver.switch_to.alert.accept()
except:
    pass

print("Consulta realizada.")

# =====================================================
# SELECIONA E TRAMITA AS PCS
# =====================================================

# Durante o teste, processa somente uma página
for pagina in range(1):

    print()
    print("=" * 60)
    print(f"PROCESSANDO PÁGINA {pagina + 1}")
    print("=" * 60)

    WebDriverWait(driver, 20).until(
        EC.presence_of_element_located(
            (By.ID, "chkSelecionarTodas")
        )
    )

    # Procura as caixas individuais das PCs
    checkboxes_pcs = driver.find_elements(
        By.CSS_SELECTOR,
        "input[name='chk_consulta']"
    )

    checkboxes_pcs = [
        checkbox
        for checkbox in checkboxes_pcs
        if checkbox.is_displayed() and checkbox.is_enabled()
    ]

    # Sem PCs selecionáveis: encerra normalmente
    if not checkboxes_pcs:
        print("ℹ️ Não existem PCs disponíveis para tramitação coletiva.")
        print("O e-Fisco não apresentou checkboxes individuais.")
        print("Execução finalizada sem tramitar registros.")
        break

    # Seleciona no máximo 20 PCs individualmente
    quantidade_selecionada = 0

    for checkbox in checkboxes_pcs[:20]:

        if not checkbox.is_selected():
            driver.execute_script(
                "arguments[0].scrollIntoView({block: 'center'});",
                checkbox
            )

            checkbox.click()

        if checkbox.is_selected():
            quantidade_selecionada += 1

    print(f"✅ {quantidade_selecionada} PC(s) selecionada(s).")

    if quantidade_selecionada == 0:
        print("❌ Nenhuma PC conseguiu ser selecionada.")
        break

    # =====================================================
    # ABRE A TRAMITAÇÃO COLETIVA
    # =====================================================

    botao_tramitar = WebDriverWait(driver, 20).until(
        EC.element_to_be_clickable(
            (By.ID, "btt_tramite_coletivo_prestacao_conta")
        )
    )

    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center'});",
        botao_tramitar
    )

    botao_tramitar.click()

    print("Tela de tramitação aberta.")

    # =====================================================
    # LIBERA A TRAMITAÇÃO
    # =====================================================

    botao_liberar = WebDriverWait(driver, 30).until(
        EC.element_to_be_clickable(
            (By.ID, "btt_liberar_tramite_prestacao_conta")
        )
    )

    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center'});",
        botao_liberar
    )

    botao_liberar.click()

    print("Botão Liberar clicado.")

    # Confirma a tramitação
    WebDriverWait(driver, 30).until(
        EC.alert_is_present()
    )

    alerta = driver.switch_to.alert

    print(f"Confirmação do e-Fisco: {alerta.text}")

    alerta.accept()

    print("Alerta confirmado.")

    # Aguarda o resultado
    time.sleep(3)

    # =====================================================
    # VERIFICA SE O e-FISCO ACEITOU OU RECUSOU
    # =====================================================

    texto_pagina = driver.find_element(
        By.TAG_NAME,
        "body"
    ).text

    texto_pagina_minusculo = texto_pagina.lower()

    if (
        "não foi possível tramitar" in texto_pagina_minusculo
        or "balancete inválido" in texto_pagina_minusculo
        or "ainda existe valor a comprovar" in texto_pagina_minusculo
    ):
        print("❌ O e-Fisco recusou uma ou mais PCs.")

        if "balancete inválido" in texto_pagina_minusculo:
            print("Motivo: balancete inválido.")

        if "ainda existe valor a comprovar" in texto_pagina_minusculo:
            print("Motivo: ainda existe valor a comprovar.")

        driver.save_screenshot(
            f"erro_tramitacao_pagina_{pagina + 1}.png"
        )

        WebDriverWait(driver, 30).until(
            EC.element_to_be_clickable(
                (By.ID, "btt_prosseguir")
            )
        ).click()

        print("Retornando para a consulta.")
        print("Execução interrompida para evitar repetição.")
        break

    # =====================================================
    # SALVA O DOCUMENTO
    # =====================================================

    print("Tramitação aceita. Procurando botão Salvar...")

    botao_salvar = WebDriverWait(driver, 600).until(
        lambda navegador: next(
            (
                elemento
                for elemento in navegador.find_elements(
                    By.XPATH,
                    "//input[contains("
                    "translate(@value,"
                    "'ABCDEFGHIJKLMNOPQRSTUVWXYZ',"
                    "'abcdefghijklmnopqrstuvwxyz'),"
                    "'salvar')]"
                )
                if elemento.is_displayed() and elemento.is_enabled()
            ),
            None
        )
    )

    botao_salvar.click()

    print("Documento salvo.")

    # =====================================================
    # PROSSEGUE
    # =====================================================

    WebDriverWait(driver, 600).until(
        EC.element_to_be_clickable(
            (By.ID, "btt_prosseguir")
        )
    ).click()

    print("Prosseguiu.")

    # Fecha possível alerta ao retornar
    try:
        WebDriverWait(driver, 10).until(
            EC.alert_is_present()
        )

        alerta = driver.switch_to.alert

        print(f"Alerta do e-Fisco: {alerta.text}")

        alerta.accept()

    except TimeoutException:
        pass

    # Aguarda a consulta reaparecer
    WebDriverWait(driver, 30).until(
        EC.presence_of_element_located(
            (By.ID, "chkSelecionarTodas")
        )
    )
