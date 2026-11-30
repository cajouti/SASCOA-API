import os
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import HTMLResponse
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(
    title="SASCOA API",
    description="API de Acompanhamento de Serviço para clientes de Oficina Automotiva",
    version="2.1.0",
    docs_url=None 
)

app.add_middleware(
   CORSMiddleware,
   allow_origins=["*"],
   allow_methods=["*"], 
   allow_headers=["*"],     
)

client = MongoClient(os.getenv("MONGO_URI"))
db = client[os.getenv("NOME_BANCO")]
col_veiculos = db[os.getenv("COLECAO_VEICULOS")]
col_funcionarios = db["funcionarios"]

# --- MODELOS DE DADOS (PYDANTIC) ---

class LoginAdmin(BaseModel):
    pin: str

class ValidacaoPinCliente(BaseModel):
    pin: str

class DecisaoPeca(BaseModel):
    preferência_compra: str
    
class EdicaoCliente(BaseModel):
    nome: str
    sobrenome: Optional[str] = ""
    data_nascimento: Optional[str] = ""
    
class EdicaoClienteVeiculoAdmin(BaseModel):
    nome_proprietario: Optional[str] = None
    cpf: Optional[str] = None
    data_nascimento: Optional[str] = None
    marca: Optional[str] = None
    modelo: Optional[str] = None
    ano: Optional[int] = None
    pin_cliente: Optional[str] = None

        
class NovoClienteVeiculo(BaseModel):
    placa: str
    nome_proprietario: str
    sobrenome_proprietario: Optional[str] = ""
    cpf: str
    data_nascimento: Optional[str] = ""
    marca: str
    modelo: str
    ano: int
    status_real: str = "Em Análise"
    descrição_resumida: str
    valor_total: float = 0.0
    pin_cliente: str = "1234"


class AtualizacaoAdminOS(BaseModel):
    status_real: str
    descrição_resumida: str
    valor_total: float
    em_falta: bool = False
    item_faltante: Optional[str] = None
    preferência_compra: Optional[str] = None
    observação_etapa: Optional[str] = "Status atualizado pelo painel administrativo."


class Funcionario(BaseModel):
    nome: str
    funcao: str
    turno_ramal: str
    pin_matricula: str
    status: str = "Ativo"

# --- FUNÇÕES AUXILIARES (LGPD E SEGURANÇA) ---

def mascarar_cpf_tela2(cpf: str) -> str:
    numeros = "".join(filter(str.isdigit, str(cpf)))
    if len(numeros) == 11:
        return f"***.{numeros[3:6]}.{numeros[6:9]}-**"
    return "***.***.***-**"


def mascarar_cpf_tela3(cpf: str) -> str:
    numeros = "".join(filter(str.isdigit, str(cpf)))
    if len(numeros) == 11:
        return f"{numeros[:3]}.***.***-{numeros[9:]}"
    return "***.***.***-**"


def mascarar_data_tela2(data_str: str) -> str:
    if "/" in str(data_str):
        partes = str(data_str).split("/")
        return f"**/**/{partes[-1]}"
    if "-" in str(data_str):
        partes = str(data_str).split("-")
        return f"**/**/{partes[0]}"
    return "**/**/****"


def verificar_admin(x_admin_pin: str):
    if x_admin_pin != os.getenv("ADMIN_PIN"):
        raise HTTPException(status_code=401, detail="Acesso negado. PIN administrativo inválido.")
    
# --- ROTAS GERAIS ---    

@app.get("/", tags=["Status"])
def status_api():
    return {"status": "online", "sistema": "SASCOA API V2.1"}

@app.get("/docs", include_in_schema=False)
def custom_swagger_ui_html():
    html = get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=app.title + " - Swagger UI",
    ).body.decode("utf-8")

    dark_mode_script = """
    <style>
        #theme-toggle-btn {
            position: fixed; top: 12px; right: 20px; z-index: 9999;
            padding: 8px 14px; border-radius: 6px; border: none;
            background: #2563eb; color: #fff; font-weight: bold;
            cursor: pointer; box-shadow: 0 2px 6px rgba(0,0,0,0.4);
        }
    </style>
    <style id="swagger-dark-theme">
        body { background-color: #121212 !important; color: #e0e0e0 !important; }
        .swagger-ui { filter: invert(88%) hue-rotate(180deg); }
        .swagger-ui .microlight { filter: invert(100%) hue-rotate(180deg); }
    </style>
    <button id="theme-toggle-btn" onclick="toggleTheme()">☀️ Modo Claro</button>
    <script>
        let isDark = true;
        function toggleTheme() {
            const style = document.getElementById('swagger-dark-theme');
            const btn = document.getElementById('theme-toggle-btn');
            if (isDark) {
                style.disabled = true;
                btn.innerText = '🌙 Modo Escuro';
                document.body.style.backgroundColor = '#ffffff';
            } else {
                style.disabled = false;
                btn.innerText = '☀️ Modo Claro';
                document.body.style.backgroundColor = '#121212';
            }
            isDark = !isDark;
        }
    </script>
    """
    return HTMLResponse(html.replace("</body>", dark_mode_script + "</body>"))

# --- TELA 1 E 2: CONSULTA PÚBLICA E AUTOATENDIMENTO DO CLIENTE ---

@app.get("/veiculos/{placa}", tags=["Tela 1 e 2 - Cliente"])
def consultar_veiculo(placa: str):
    doc = col_veiculos.find_one({"placa": placa.upper()}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Placa não encontrada.")

    # Mascara dados dentro do objeto aninhado 'proprietário'
    prop = doc.get("proprietário") or doc.get("proprietario")
    if isinstance(prop, dict):
        if "cpf" in prop:
            prop["cpf"] = mascarar_cpf_tela2(prop["cpf"])
        if "data_nascimento" in prop:
            prop["data_nascimento"] = mascarar_data_tela2(prop["data_nascimento"])

    doc.pop("pin_cliente", None)
    return doc


@app.post("/veiculos/{placa}/validar-pin", tags=["Tela 2 - Autoatendimento"])
def validar_pin_cliente(placa: str, payload: ValidacaoPinCliente):
    doc = col_veiculos.find_one({"placa": placa.upper()})
    if not doc:
        raise HTTPException(status_code=404, detail="Veículo não encontrado.")

    pin_salvo = doc.get("pin_cliente", "1234")
    if payload.pin != pin_salvo:
        raise HTTPException(status_code=401, detail="PIN do cliente incorreto.")
    return {"autorizado": True, "mensagem": "Edição desbloqueada com sucesso."}


@app.put("/veiculos/{placa}/cliente", tags=["Tela 2 - Autoatendimento"])
def editar_cadastro_cliente(placa: str, dados: EdicaoCliente, x_cliente_pin: str = Header(None)):
    doc = col_veiculos.find_one({"placa": placa.upper()})
    if not doc:
        raise HTTPException(status_code=404, detail="Veículo não encontrado.")

    if x_cliente_pin != doc.get("pin_cliente", "1234"):
        raise HTTPException(status_code=401, detail="PIN necessário para alterar os dados.")

    atualizacoes = {"proprietário.nome": dados.nome}
    if dados.sobrenome:
        atualizacoes["proprietário.sobrenome"] = dados.sobrenome
    if dados.data_nascimento:
        atualizacoes["proprietário.data_nascimento"] = dados.data_nascimento

    col_veiculos.update_one({"placa": placa.upper()}, {"$set": atualizacoes})
    return {"mensagem": "Dados do proprietário atualizados com sucesso."}


@app.patch("/veiculos/{placa}/pecas", tags=["Tela 2 - Autoatendimento"])
def registrar_decisao_peca(placa: str, decisao: DecisaoPeca):
    res = col_veiculos.update_one(
        {"placa": placa.upper()},
        {"$set": {"pecas.preferência_compra": decisao.preferência_compra}}
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Veículo não encontrado.")
    return {"mensagem": f"Preferência '{decisao.preferência_compra}' registrada."}


@app.delete("/veiculos/{placa}/cliente", tags=["Tela 2 - Autoatendimento"])
def excluir_cadastro_cliente(placa: str, x_cliente_pin: str = Header(None)):
    doc = col_veiculos.find_one({"placa": placa.upper()})
    if not doc:
        raise HTTPException(status_code=404, detail="Veículo não encontrado.")

    if x_cliente_pin != doc.get("pin_cliente", "1234"):
        raise HTTPException(status_code=401, detail="PIN necessário para excluir o registro.")

    col_veiculos.delete_one({"placa": placa.upper()})
    return {"mensagem": "Registro excluído com sucesso."}

# --- TELA 3: PAINEL ADMINISTRATIVO ---

@app.post("/admin/login", tags=["Tela 3 - Administração"])
def login_admin(credencial: LoginAdmin):
    verificar_admin(credencial.pin)
    return {"autorizado": True, "mensagem": "Acesso liberado ao Painel SASCOA."}


@app.get("/admin/veiculos", tags=["Tela 3 - Administração"])
def listar_clientes_veiculos(x_admin_pin: str = Header(None)):
    verificar_admin(x_admin_pin)
    lista = list(col_veiculos.find({}, {"_id": 0, "pin_cliente": 0}))
    for item in lista:
        prop = item.get("proprietário") or item.get("proprietario")
        if isinstance(prop, dict) and "cpf" in prop:
            prop["cpf"] = mascarar_cpf_tela3(prop["cpf"])
    return lista


@app.post("/admin/veiculos", tags=["Tela 3 - Administração"])
def cadastrar_cliente_os(novo: NovoClienteVeiculo, x_admin_pin: str = Header(None)):
    verificar_admin(x_admin_pin)
    placa_formatada = novo.placa.upper()

    if col_veiculos.find_one({"placa": placa_formatada}):
        raise HTTPException(status_code=400, detail="Já existe um veículo cadastrado com esta placa.")

    agora = datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ")

    documento_mongo = {
        "placa": placa_formatada,
        "status_real": novo.status_real,
        "descrição_resumida": novo.descrição_resumida,
        "valor_total": novo.valor_total,
        "última_atualização": agora,
        "pin_cliente": novo.pin_cliente,
        "proprietário": {
            "nome": novo.nome_proprietario,
            "sobrenome": novo.sobrenome_proprietario,
            "cpf": novo.cpf,
            "data_nascimento": novo.data_nascimento
        },
        "veículo": {
            "marca": novo.marca,
            "modelo": novo.modelo,
            "ano": novo.ano,
            "cor": novo.cor
        },
        "pecas": {
            "em_falta": False,
            "preferência_compra": None
        },
        "histórico_manutencoes": [
            {
                "data": agora,
                "etapa": novo.status_real,
                "observação": "Veículo cadastrado no sistema SASCOA."
            }
        ]
    }

    col_veiculos.insert_one(documento_mongo)
    return {"mensagem": "Cliente e Ordem de Serviço cadastrados com sucesso."}

@app.put("/admin/clientes/{placa}", tags=["Tela 3 - Administração"])
def editar_cliente_veiculo_admin(placa: str, dados: dict, x_admin_pin: str = Header(None)):
    verificar_admin(x_admin_pin)
    campos_set = {}

    mapeamento = {
        "nome_proprietario": "proprietário.nome",
        "sobrenome_proprietario": "proprietário.sobrenome",
        "cpf": "proprietário.cpf",
        "data_nascimento": "proprietário.data_nascimento",
        "marca": "veículo.marca",
        "modelo": "veículo.modelo",
        "ano": "veículo.ano",
        "cor": "veículo.cor",
        "pin_cliente": "pin_cliente"
    }

    for chave_json, caminho_mongo in mapeamento.items():
        if chave_json in dados and dados[chave_json] is not None:
            campos_set[caminho_mongo] = dados[chave_json]

    if not campos_set:
        raise HTTPException(status_code=400, detail="Nenhum dado válido enviado para edição.")

    res = col_veiculos.update_one({"placa": placa.upper()}, {"$set": campos_set})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Veículo/Cliente não encontrado.")
    return {"mensagem": "Cadastro do cliente e veículo atualizado com sucesso."}


@app.put("/admin/veiculos/{placa}", tags=["Tela 3 - Administração"])
def editar_os_admin(placa: str, dados: AtualizacaoAdminOS, x_admin_pin: str = Header(None)):
    verificar_admin(x_admin_pin)
    doc_atual = col_veiculos.find_one({"placa": placa.upper()})
    if not doc_atual:
        raise HTTPException(status_code=404, detail="Veículo não encontrado.")
    
    agora = datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ")

    campos_set = {
        "status_real": dados.status_real,
        "descrição_resumida": dados.descrição_resumida,
        "valor_total": dados.valor_total,
        "última_atualização": agora,
        "pecas.em_falta": dados.em_falta,
        "pecas.preferência_compra": dados.preferência_compra
    }
    if dados.item_faltante is not None:
        campos_set["pecas.item_faltante"] = dados.item_faltante

    # Verifica o último item do histórico para evitar duplicidade por clique duplo
    historico = doc_atual.get("histórico_manutencoes", [])
    ultimo_item = historico[-1] if historico else {}
    ja_registrado = (
        ultimo_item.get("etapa") == dados.status_real and
        ultimo_item.get("observação") == dados.observação_etapa
    )

    operacao = {"$set": campos_set}
    if not ja_registrado:
        operacao["$push"] = {
            "histórico_manutencoes": {
                "data": agora,
                "etapa": dados.status_real,
                "observação": dados.observação_etapa
            }
        }

    col_veiculos.update_one({"placa": placa.upper()}, operacao)
    return {"mensagem": "Ordem de Serviço atualizada com sucesso!"}

@app.delete("/admin/veiculos/{placa}", tags=["Tela 3 - Administração"])
def excluir_os_admin(placa: str, x_admin_pin: str = Header(None)):
    verificar_admin(x_admin_pin)
    res = col_veiculos.delete_one({"placa": placa.upper()})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Ordem de Serviço / Veículo não encontrado.")
    return {"mensagem": f"Registro da placa {placa.upper()} excluído pelo administrador."}

# --- TELA 3: GESTÃO DE FUNCIONÁRIOS ---

@app.get("/admin/funcionarios", tags=["Tela 3 - Funcionários"])
def listar_funcionarios(x_admin_pin: str = Header(None)):
    verificar_admin(x_admin_pin)
    return list(col_funcionarios.find({}, {"_id": 0}))


@app.post("/admin/funcionarios", tags=["Tela 3 - Funcionários"])
def cadastrar_funcionario(func: Funcionario, x_admin_pin: str = Header(None)):
    verificar_admin(x_admin_pin)
    if col_funcionarios.find_one({"pin_matricula": func.pin_matricula}):
        raise HTTPException(status_code=400, detail="Matrícula/PIN já cadastrada.")
    col_funcionarios.insert_one(func.model_dump())
    return {"mensagem": "Colaborador cadastrado com sucesso."}

@app.put("/admin/funcionarios/{pin_matricula}", tags=["Tela 3 - Funcionários"])
def editar_funcionario(pin_matricula: str, func: Funcionario, x_admin_pin: str = Header(None)):
    verificar_admin(x_admin_pin)
    res = col_funcionarios.update_one({"pin_matricula": pin_matricula}, {"$set": func.model_dump()})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Colaborador não encontrado.")
    return {"mensagem": "Colaborador atualizado."}

@app.delete("/admin/funcionarios/{pin_matricula}", tags=["Tela 3 - Funcionários"])
def excluir_funcionario(pin_matricula: str, x_admin_pin: str = Header(None)):
    verificar_admin(x_admin_pin)
    res = col_funcionarios.delete_one({"pin_matricula": pin_matricula})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Colaborador não encontrado.")
    return {"mensagem": "Colaborador removido."}

