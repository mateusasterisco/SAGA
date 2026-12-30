"""Validação comum às capturas isoladas e à varredura."""

def conferir(estado, ajustes, tolerancia, inicio=None):
    if estado.simulado or not estado.conectado or estado.obsoleto:
        raise ValueError("É preciso receber dados atuais do ESP32 real nas duas torres.")
    if estado.idade_s is None or estado.idade_s > .35:
        raise ValueError("A telemetria está atrasada há mais de 350 ms. Confira a conexão.")
    if not 0 < tolerancia <= 90:
        raise ValueError("Informe uma tolerância positiva de até 90°.")
    for chave, leitura in zip("AB", (estado.a, estado.b)):
        cfg = ajustes[chave]
        if not leitura.estavel or leitura.elevacao_deg is None:
            raise ValueError(f"Torre {chave} sem leitura estável. Aguarde a acomodação.")
        if leitura.fim_min and leitura.fim_max:
            raise ValueError(f"Confira os fins de curso da torre {chave}. Ambos estão ativos.")
        if not cfg["pino"] or cfg["zero_deg"] is None:
            raise ValueError(f"Defina o zero em nível e informe o pino da torre {chave}.")
        if abs(leitura.elevacao_deg - cfg["nominal_deg"]) > tolerancia:
            raise ValueError(f"Elevação da torre {chave} fora da tolerância.")
        if inicio:
            anterior = inicio[chave]
            if any(getattr(leitura,k) != anterior[k] for k in ("pulsos","fim_min","fim_max")):
                raise ValueError(f"Mudança de pulsos ou contatos na torre {chave}.")
            if abs(leitura.elevacao_deg - anterior["elevacao_deg"]) > tolerancia:
                raise ValueError(f"A elevação da torre {chave} mudou durante a captura.")


