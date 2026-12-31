"""Perfis determinísticos e firmware de bancada para ESP32 clássico.

Nenhuma operação aqui abre a porta USB. A gravação é uma ação separada e
confirmada no painel. Consulte docs/PERFIL-ESP32.md antes de ligar a bancada.
"""
from hashlib import sha256
import json
import math
import re

import saga_firmware as usb


TIPOS = ("desligado", "analogico", "digital", "pulsos")
GPIO_SAIDA = (13, 14, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33)
GPIO_ENTRADA = GPIO_SAIDA + (34, 35)
GPIO_ADC = (32, 33, 34, 35)
ERROS = {0: "Sem falha", 1: "Fim de curso acionado ou cabo aberto",
         2: "Tempo de referência ou comunicação esgotado",
         3: "Comando inválido", 4: "Falta referenciar as torres",
         5: "Movimento fora do limite", 6: "Comando durante o movimento"}


def perfil_padrao():
    def eixo(step, direcao, enable, minimo, maximo, pino):
        return dict(step=step, dir=direcao, enable=enable, min=minimo, max=maximo,
                    passos=200, micro=8, reducao=1.0, limite=90.0, velocidade=100,
                    inverter=False, sensor="desligado", pino=pino, ganho=1.0, offset=0.0)
    return dict(versao=1, motores=False, mpu6050=False, adxl345=False, sda=21, scl=22,
                A=eixo(13, 14, 18, 26, 27, 34), B=eixo(19, 23, 25, 32, 33, 35))


def perfil_torre():
    """Pinagem do projeto de referência SAGA_Torre_ESP32, com saídas inibidas."""
    p = perfil_padrao()
    p["adxl345"] = True
    p["A"].update(step=18, dir=19, enable=13, min=27, max=32, pino=25, sensor="pulsos")
    p["B"].update(step=16, dir=17, enable=14, min=33, max=23, pino=26, sensor="pulsos")
    return p


def _numero(valor, campo, minimo, maximo, inteiro=False):
    try:
        if type(valor) not in (str, int, float):
            raise ValueError
        texto = str(valor).strip().replace(",", ".")
        if inteiro and not re.fullmatch(r"[0-9]+", texto):
            raise ValueError
        n = int(texto) if inteiro else float(texto)
        if not math.isfinite(n) or not minimo <= n <= maximo:
            raise ValueError
        return n
    except (ValueError, OverflowError):
        raise ValueError(f"{campo} precisa estar entre {minimo} e {maximo}.") from None


def validar_perfil(perfil):
    """Devolve cópia tipada sem campos extras. Só pinos ativos ocupam a placa."""
    modelo = perfil_padrao()
    if type(perfil) is not dict:
        raise ValueError("O perfil deve ser um objeto JSON.")
    perfil = {"adxl345": False, **perfil}
    if perfil.keys() != modelo.keys():
        raise ValueError("Perfil de bancada incompleto ou com campos desconhecidos.")
    for k in ("A", "B"):
        if type(perfil[k]) is not dict or perfil[k].keys() != modelo[k].keys():
            raise ValueError("Perfil de bancada incompleto ou com campos desconhecidos.")
    if type(perfil["versao"]) is not int or perfil["versao"] != 1:
        raise ValueError("Este perfil exige a versão 1.")
    usados = {}

    def pino(valor, campo, lista, ativo=True):
        n = _numero(valor, campo, 0, 39, True)
        if n not in lista:
            raise ValueError(f"GPIO {n} incompatível com {campo}. Escolha entre {lista}.")
        if ativo:
            if n in usados:
                raise ValueError(f"GPIO {n} repetido em {usados[n]} e {campo}.")
            usados[n] = campo
        return n

    for campo in ("motores", "mpu6050", "adxl345"):
        if type(perfil[campo]) is not bool:
            raise ValueError(f"Selecione sim ou não para {campo}.")
        modelo[campo] = perfil[campo]
    if modelo["mpu6050"] and modelo["adxl345"]:
        raise ValueError("Escolha apenas um modelo de acelerômetro para as duas torres.")
    for campo in ("sda", "scl"):
        modelo[campo] = pino(perfil[campo], campo.upper(), GPIO_SAIDA,
                             modelo["mpu6050"] or modelo["adxl345"])
    for eixo in ("A", "B"):
        origem, cfg = perfil[eixo], modelo[eixo]
        for k in ("step", "dir", "enable", "min", "max"):
            cfg[k] = pino(origem[k], eixo + "." + k, GPIO_SAIDA, modelo["motores"])
        if type(origem["inverter"]) is not bool:
            raise ValueError(f"Confira o sentido da torre {eixo}.")
        cfg["inverter"] = origem["inverter"]
        tipo = origem["sensor"]
        if type(tipo) is not str or tipo not in TIPOS:
            raise ValueError(f"Tipo de sensor inválido na torre {eixo}.")
        cfg["sensor"] = tipo
        cfg["pino"] = pino(origem["pino"], f"sensor {eixo}",
                           GPIO_ADC if tipo == "analogico" else GPIO_ENTRADA, tipo != "desligado")
        for k, minimo, maximo, inteiro in (
            ("passos", 1, 10000, True), ("micro", 1, 256, True),
            ("reducao", 0.001, 10000, False), ("limite", 0.001, 180, False),
            ("velocidade", 1, 500, True), ("ganho", -1e6, 1e6, False),
            ("offset", -1e6, 1e6, False),
        ):
            cfg[k] = _numero(origem[k], eixo + "." + k, minimo, maximo, inteiro)
        if not cfg["ganho"]:
            raise ValueError(f"O ganho do sensor {eixo} não pode ser zero.")
        if cfg["micro"] & (cfg["micro"] - 1):
            raise ValueError(f"Micropassos de {eixo} devem ser potência de dois.")
        volta = usb.pulsos_por_volta(cfg["passos"], cfg["micro"], cfg["reducao"])
        if volta > 1_000_000:
            raise ValueError(f"Use até 1.000.000 de pulsos por volta na torre {eixo}.")
        if modelo["motores"] and _limite(cfg) * volta < 360000:
            raise ValueError(f"O limite da torre {eixo} não permite nem um passo.")
    return modelo


def _limite(cfg):
    # Truncar para dentro do curso mecânico, em resolução de um miligrau.
    return math.floor(cfg["limite"] * 1000 + 1e-9)


def codigo_perfil(perfil):
    dados = json.dumps(validar_perfil(perfil), sort_keys=True, separators=(",", ":"))
    return "BANCADA_" + sha256(dados.encode("ascii")).hexdigest()[:8]


def gerar(perfil):
    p = validar_perfil(perfil)

    def eixo(c):
        dados = [c[k] for k in ("step", "dir", "enable", "min", "max", "pino")]
        dados += [TIPOS.index(c["sensor"]), int(c["inverter"]), c["velocidade"], _limite(c),
                  usb.pulsos_por_volta(c["passos"], c["micro"], c["reducao"]),
                  c["ganho"], c["offset"]]
        return "{" + ", ".join(map(str, dados)) + "}"

    # Os únicos textos provenientes do perfil são números validados e seu identificador.
    return (_SKETCH.replace("@PERFIL@", codigo_perfil(p))
            .replace("@MOTORES@", str(int(p["motores"])))
            .replace("@MPU@", str(int(p["mpu6050"])))
            .replace("@ADXL@", str(int(p["adxl345"])))
            .replace("@SDA@", str(p["sda"])).replace("@SCL@", str(p["scl"]))
            .replace("@A@", eixo(p["A"])).replace("@B@", eixo(p["B"])))


def exportar(destino, perfil):
    return usb.exportar(destino, fonte=gerar(perfil))


class Compilacao(usb.Compilacao):
    def __init__(self, cli, perfil):
        super().__init__(cli, fonte=gerar(perfil))


_SKETCH = r'''// SAGA | @PERFIL@ | ESP32 classico, UART 115200
// STEP/DIR e nENABLE ativo em LOW. Exigir pull-up externo em nENABLE.
// Quatro contatos NC a GND. Prever corte de potencia independente.
// Conferir pinagem, sentido, curso e corrente com potencia desligada.
#include <Arduino.h>
#include <Wire.h>
#include <driver/gpio.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#if !defined(CONFIG_IDF_TARGET_ESP32) || defined(BOARD_HAS_PSRAM)
#error "Selecione ESP32 Dev Module (ESP32 WROOM classico sem PSRAM)"
#endif

constexpr bool motores = @MOTORES@;
constexpr bool adxl = @ADXL@;
constexpr bool inclinacao = @MPU@ || adxl;
struct Eixo {
  int step, dir, en, inferior, superior, sensor, tipo, inverter, velocidade, limite;
  double volta, ganho, offset;
};
const Eixo cfg[2] = {@A@, @B@};
volatile uint32_t contagem[2] = {};
void IRAM_ATTR contarA() { ++contagem[0]; }
void IRAM_ATTR contarB() { ++contagem[1]; }

class Bancada {
  bool referencia = false, ocupado = false, imu[2] = {};
  int pos[2] = {}, alvo[2] = {}, erro = 0, id = 0;
  uint32_t ultimo[2] = {}, contato = 0, relatorio = 0, inicioLinha = 0;
  char linha[64], pacote[512];
  size_t usados = 0, cursor = 0, total = 0;
  bool descartar = false;

  static void nivel(int pin, int valor) {
    gpio_set_level((gpio_num_t)pin, valor);
  }
  static void saida(int pin, int inicial) {
    // Preparar o latch antes de habilitar a saida.
    gpio_reset_pin((gpio_num_t)pin);
    nivel(pin, inicial);
    gpio_set_direction((gpio_num_t)pin, GPIO_MODE_OUTPUT);
  }
  static const char *tf(bool v) { return v ? "true" : "false"; }
  static int graus(int i, int passos) {
    return (int)lround(passos * 360000.0 / cfg[i].volta);
  }
  bool limites() {
    for (const Eixo &e : cfg)
      if (digitalRead(e.inferior) || digitalRead(e.superior)) return true;
    return false;
  }
  void parar(int motivo) {
    for (const Eixo &e : cfg) {
      nivel(e.en, HIGH);
      nivel(e.step, LOW);
    }
    ocupado = referencia = false;
    erro = motivo;
  }
  void vigiar() {
    if (limites()) parar(1);
    else if (referencia && (uint32_t)(millis() - contato) >= (ocupado ? 750u : 30000u))
      parar(2);
  }
  void avancar() {
    vigiar();
    if (!ocupado) return;
    for (int i=0; i<2; ++i) {
      const Eixo &e = cfg[i];
      if (pos[i] == alvo[i] || (uint32_t)(micros()-ultimo[i]) <
          (1000000u + e.velocidade - 1u) / e.velocidade) continue;
      vigiar();
      if (!ocupado) return;
      nivel(e.step, HIGH);
      delayMicroseconds(8);
      nivel(e.step, LOW);
      pos[i] += alvo[i] > pos[i] ? 1 : -1;
      ultimo[i] = micros();  // Sem rajadas para compensar atrasos.
    }
    if (pos[0] == alvo[0] && pos[1] == alvo[1]) {
      ocupado = false;
      contato = millis(); // Retencao limitada depois da chegada.
    }
  }
  static bool numero(const char *s, int &valor, int teto, bool sinal=false) {
    bool neg = sinal && *s == '-';
    if (neg) ++s;
    if (!*s) return false;
    int v = 0;
    while (*s) {
      const int d = *s++ - '0';
      if (d < 0 || d > 9 || v > (teto-d)/10) return false;
      v = v*10+d;
    }
    valor = neg ? -v : v;
    return true;
  }
  void ordem() {
    char *item[6];
    int n = 0, seq = 0;
    for (char *s=linha; *s && n<6;) {
      if (*s==' ') { ++s; continue; }
      item[n++]=s;
      while (*s && *s!=' ') ++s;
      if (*s) *s++=0;
    }
    if (n<3 || strcmp(item[0],"SAGA") || !numero(item[2],seq,2147483647) || !seq)
      return parar(3);
    const char *op = item[1];
    if (!strcmp(op,"STOP")) { id = seq; return parar(n==3 ? 0 : 3); }
    vigiar();
    if (!strcmp(op,"PING")) {
      if (n!=3) return parar(3);
      if (ocupado && seq==id) contato = millis();
      return;
    }
    if (seq == id) return; // Ignorar retransmissao do ultimo comando.
    id = seq;
    if (limites()) return parar(1);
    if (ocupado) return parar(6);
    if (!strcmp(op,"ZERO") && n==3) {
      parar(0);
      pos[0] = pos[1] = alvo[0] = alvo[1] = 0;
      referencia = true;
      contato = millis();
      return;
    }
    if (!referencia) return parar(4);
    bool duplo = !strcmp(op,"MOVE");
    if (n!=5 || (!duplo && (strcmp(op,"GIRO") ||
        (strcmp(item[3],"A") && strcmp(item[3],"B"))))) return parar(3);
    int destino[2] = {pos[0],pos[1]};
    for (int i=0; i<2; ++i) {
      if (!duplo && item[3][0]!='A'+i) continue;
      int ang;
      const Eixo &e = cfg[i];
      if (!numero(item[duplo ? 3+i : 4],ang,360000,true)) return parar(3);
      if (abs(ang)>e.limite) return parar(5);
      destino[i] = (int)lround(ang * e.volta / 360000.0);
      if (abs(destino[i])*360000.0 > e.limite*e.volta) return parar(5);
    }
    // Aplicar o par apenas depois de validar integralmente os dois alvos.
    for (int i=0; i<2; ++i) {
      alvo[i] = destino[i];
      if (alvo[i] == pos[i]) continue;
      const Eixo &e = cfg[i];
      nivel(e.dir, (alvo[i] > pos[i]) != (bool)e.inverter);
      nivel(e.en, LOW);
      ultimo[i] = micros();
      ocupado = true;
    }
    contato = millis();
  }
  void ler() {
    if (usados && (uint32_t)(millis()-inicioLinha) >= 250u) {
      usados=0;
      descartar=true;
      parar(3);
    }
    for (int i=0; i<96 && Serial.available(); ++i) {
      int c = Serial.read();
      if (c=='\n') {
        if (!descartar && usados) {
          if (linha[usados-1]=='\r') --usados;
          linha[usados]=0;
          ordem();
        }
        usados=0;
        descartar=false;
      } else if (!descartar) {
        if ((c!='\r' && (c<32 || c>126)) || usados>=sizeof(linha)-1) {
          parar(3);
          usados=0;
          descartar=true;
        } else {
          if (!usados) inicioLinha=millis();
          linha[usados++]=(char)c;
        }
      }
    }
  }
  static bool reg(int end, int indice, int v) {
    Wire.beginTransmission((uint8_t)end);
    Wire.write((uint8_t)indice);
    Wire.write((uint8_t)v);
    return Wire.endTransmission()==0;
  }
  static bool receber(int end, int indice, size_t n) {
    Wire.beginTransmission((uint8_t)end);
    Wire.write((uint8_t)indice);
    if (Wire.endTransmission(false)!=0) return false;
    return Wire.requestFrom((uint8_t)end,n)==n && (size_t)Wire.available()>=n;
  }
  static int endereco(int i) {
    return adxl ? (i ? 0x1D : 0x53) : (0x68+i);
  }
  static bool configurarIMU(int end) {
    if (adxl) {
      return receber(end,0x00,1) && Wire.read()==0xE5 &&
             reg(end,0x2D,0) && reg(end,0x31,0x08) && reg(end,0x2C,0x08) &&
             reg(end,0x2E,0) && reg(end,0x2D,0x08);
    }
    return receber(end,0x75,1) && Wire.read()==0x68 &&
           reg(end,0x6B,0) && reg(end,0x1C,0);
  }
  void torre(int i, char *out, size_t tam) {
    const Eixo &e=cfg[i];
    char g[40]="null", bruto[12]="null", valor[32]="null";
    // Nao bloquear a geracao de pulsos com transacoes I2C.
    if (!ocupado && imu[i] && receber(endereco(i),adxl ? 0x32 : 0x3B,6)) {
      double a[3];
      bool valido=true;
      for (int j=0;j<3;++j) {
        int x=Wire.read(), y=Wire.read();
        int16_t amostra=adxl ? (int16_t)((y<<8) | x) : (int16_t)((x<<8) | y);
        a[j]=amostra / (adxl ? 256.0 : 16384.0);
        if (fabs(a[j])>2.0) valido=false;
      }
      if (valido) snprintf(g,sizeof(g),"[%.4f,%.4f,%.4f]",a[0],a[1],a[2]);
    }
    if (e.tipo) {
      uint32_t u = e.tipo==1 ? (uint32_t)analogRead(e.sensor)
                   : e.tipo==2 ? (uint32_t)digitalRead(e.sensor) : contagem[i];
      snprintf(bruto,sizeof(bruto),"%lu",(unsigned long)u);
      snprintf(valor,sizeof(valor),"%.10g",u*e.ganho + e.offset);
    }
    snprintf(out,tam,"{\"g\":%s,\"p\":%s,\"min\":%s,\"max\":%s,\"bruto\":%s,\"v\":%s}",
      g,e.tipo==3 ? bruto : "null",motores ? tf(digitalRead(e.inferior)) : "null",
      motores ? tf(digitalRead(e.superior)) : "null",bruto,valor);
  }
  void telemetria() {
    if (cursor==total && (uint32_t)(millis()-relatorio)>=100u) {
      char a[144], b[144], m[232]="";
      torre(0,a,sizeof(a));
      torre(1,b,sizeof(b));
      if (motores) {
        vigiar();
        snprintf(m,sizeof(m),",\"motor\":{\"versao\":1,\"habilitado\":true,\"ref\":%s,"
          "\"a\":%d,\"b\":%d,\"min_a\":%d,\"max_a\":%d,\"min_b\":%d,\"max_b\":%d,"
          "\"movendo\":%s,\"id\":%d,\"erro\":%d,\"independente\":true}",
          tf(referencia),graus(0,pos[0]),graus(1,pos[1]),-cfg[0].limite,cfg[0].limite,
          -cfg[1].limite,cfg[1].limite,tf(ocupado),id,erro);
      }
      relatorio=millis();
      int n = snprintf(pacote,sizeof(pacote),"{\"saga\":1,\"perfil\":\"@PERFIL@\","
        "\"ms\":%lu,\"A\":%s,\"B\":%s%s}\n",(unsigned long)relatorio,a,b,m);
      if (n<=0 || n>=(int)sizeof(pacote)) {
        if (motores) parar(3);
        return;
      }
      total=n;
      cursor=0;
    }
    int disponivel=Serial.availableForWrite();
    if (disponivel>0 && cursor<total) {
      size_t faltam=total-cursor;
      cursor+=Serial.write((const uint8_t*)pacote+cursor,
        faltam<(size_t)disponivel ? faltam : (size_t)disponivel);
    }
  }
public:
  void iniciar() {
    if (motores) {
      for (const Eixo &e : cfg) saida(e.en,HIGH);
      for (const Eixo &e : cfg) {
        saida(e.step,LOW);
        saida(e.dir,LOW);
        pinMode(e.inferior,INPUT_PULLUP);
        pinMode(e.superior,INPUT_PULLUP);
      }
    }
    Serial.begin(115200);
    for (int i=0;i<2;++i) {
      const Eixo &e=cfg[i];
      if (e.tipo==1) analogReadResolution(12);
      if (e.tipo>=2) pinMode(e.sensor,INPUT);
      if (e.tipo==3) attachInterrupt(e.sensor,i ? contarB : contarA,RISING);
    }
    if (inclinacao && Wire.begin(@SDA@,@SCL@,100000)) {
      Wire.setTimeOut(10);
      for (int i=0;i<2;++i) imu[i]=configurarIMU(endereco(i));
    }
  }
  void ciclo() {
    if (motores) {
      vigiar();
      ler();
      avancar();
    }
    telemetria();
    delay(1);
  }
};
Bancada bancada;
void setup() { bancada.iniciar(); }
void loop() { bancada.ciclo(); }
'''
