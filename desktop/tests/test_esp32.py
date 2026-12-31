"""Ensaios do gerador e da máquina de estados C++ sem abrir portas USB."""
import json
import os
from pathlib import Path
import subprocess
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

import saga_esp32 as fw
from saga_sensores import interpretar_quadro


class Perfil(TestCase):
    def test_padrao_passivo_e_deterministico(self):
        p = fw.perfil_padrao()
        self.assertFalse(p["motores"] or p["adxl345"] or p["mpu6050"])
        self.assertEqual([p[k]["sensor"] for k in "AB"], ["desligado"] * 2)
        codigo = fw.gerar(p)
        self.assertIn("constexpr bool motores = 0;", codigo)
        self.assertNotIn("@", codigo)
        self.assertEqual(codigo, fw.gerar(json.loads(json.dumps(p, sort_keys=True))))
        self.assertIn(fw.codigo_perfil(p), codigo)
        p["B"]["ganho"] = "1,25"
        self.assertNotEqual(fw.codigo_perfil(p), fw.codigo_perfil(fw.perfil_padrao()))
        self.assertEqual(fw.validar_perfil(p)["B"]["ganho"], 1.25)
        self.assertEqual(p["B"]["ganho"], "1,25")

    def test_torre(self):
        p = fw.perfil_torre()
        self.assertTrue(p["adxl345"])
        self.assertFalse(p["motores"])
        self.assertEqual(p["A"]["pino"], 25)
        self.assertEqual(p["B"]["pino"], 26)
        p["motores"] = True
        self.assertEqual(p, fw.validar_perfil(p))
        self.assertIn("constexpr bool adxl = 1;", fw.gerar(p))
        p["mpu6050"] = True
        with self.assertRaisesRegex(ValueError, "acelerômetro"):
            fw.gerar(p)

    def test_conflitos_ativos_e_gpio_reservado(self):
        p = fw.perfil_padrao()
        p["motores"] = True
        p["A"].update(sensor="analogico", pino=32)
        with self.assertRaisesRegex(ValueError, "GPIO 32"):
            fw.gerar(p)
        p["motores"] = False
        self.assertEqual(fw.validar_perfil(p), p)
        for pino in (0, 1, 3, 5, 6, 11, 12, 15, 21, 36, 38, 39):
            p["A"]["pino"] = pino
            with self.subTest(pino=pino), self.assertRaises(ValueError):
                fw.gerar(p)
        p["A"].update(sensor="pulsos", pino=21)
        p["mpu6050"] = True
        with self.assertRaisesRegex(ValueError, "repetido"):
            fw.gerar(p)

    def test_campos_invalidos_ou_codigo_injetado(self):
        for campo, valor in (("step", True), ("step", 34), ("dir", 12),
                             ("min", 35), ("inverter", 1), ("limite", 180.01),
                             ("reducao", 0), ("velocidade", 501), ("micro", 3),
                             ("sensor", "analogico;"), ("ganho", float("nan")),
                             ("offset", "inf"), ("ganho", "0"), ("passos", "2;{}")):
            with self.subTest(campo=campo), self.assertRaises(ValueError):
                p = fw.perfil_padrao()
                p["A"][campo] = valor
                fw.gerar(p)
        for item in (None, [], {}, {"motores": 1}, {"B": None}, {"injetado": "x"}):
            with self.subTest(perfil=item), self.assertRaises(ValueError):
                fw.gerar(dict(fw.perfil_padrao(), **item) if item else item)

    def test_resolucao(self):
        p = fw.perfil_padrao()
        p["motores"] = True
        p["A"]["limite"] = 0.1
        with self.assertRaisesRegex(ValueError, "passo"):
            fw.gerar(p)
        p["A"]["reducao"] = 1000
        with self.assertRaisesRegex(ValueError, "pulsos"):
            fw.gerar(p)

    def test_exportacao_nao_substitui(self):
        p = fw.perfil_torre()
        with TemporaryDirectory() as pasta:
            arquivo = fw.exportar(pasta, p)
            self.assertEqual(arquivo.read_text(encoding="utf-8"), fw.gerar(p))
            with self.assertRaises(FileExistsError):
                fw.exportar(pasta, p)


# No ensaio opcional, o próprio .ino é compilado com o relógio e os periféricos
# substituídos por objetos locais. O executável só existe na pasta temporária.
_ARDUINO = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CONFIG_IDF_TARGET_ESP32 1
#define IRAM_ATTR
enum {LOW=0, HIGH=1, INPUT, INPUT_PULLUP, RISING, GPIO_MODE_OUTPUT};
typedef int gpio_num_t;
uint32_t tempo=0, passo[40]={};
int pinos[40]={}, saidas=0;
uint32_t millis() {return tempo;}
uint32_t micros() {return tempo*1000u;}
void delay(int n) {tempo+=n;}
void delayMicroseconds(int n) {if(n<8) abort();}
void gpio_reset_pin(int) {}
void gpio_set_level(int p,int v) {
  if (!pinos[p] && v) ++passo[p];
  pinos[p]=v;
}
void gpio_set_direction(int,int) {++saidas;}
void pinMode(int,int) {}
int digitalRead(int p) {return pinos[p];}
void analogReadResolution(int bits) {if(bits!=12) abort();}
int analogRead(int) {return 2048;}
void attachInterrupt(int, void(*)(),int) {}
struct Porta {
  const char *rx="";
  void begin(int b) {if(b!=115200) abort();}
  int available() {return *rx!=0;}
  int read() {return *rx++;}
  int availableForWrite() {return 128;}
  size_t write(const uint8_t* b,size_t n) {return fwrite(b,1,n,stdout);}
} Serial;
struct I2C {
  int restante=0, endereco=0, indice=0;
  bool begin(int,int,int) {return true;}
  void setTimeOut(int) {}
  void beginTransmission(uint8_t end) {endereco=end;indice=-1;}
  void write(uint8_t dado) {if(indice<0) indice=dado;}
  int endTransmission(bool=true) {return 0;}
  size_t requestFrom(uint8_t,size_t n) {restante=(int)n;return n;}
  int available() {return restante;}
  int read() {
    --restante;
    if(indice==0) return 0xE5;
    if(indice==0x75) return 0x68;
    if(indice==0x3B && restante==1) return 64;
    if(indice==0x32 && restante==0) return 1;
    return 0;
  }
} Wire;
"""

_TESTE = r"""
#define CONFIRA(x) do{if(!(x)){fprintf(stderr,"falha na linha %d: %s\n",__LINE__,#x);return 1;}}while(0)
void t(int n=1) {while(n--) loop();}
void cmd(const char* ordem) {Serial.rx=ordem; t();}
int main() {
  setup();
  if(!motores) {
    cmd("SAGA ZERO 1\nSAGA MOVE 2 1000 1000\n");
    t(210);
    CONFIRA(saidas==0);
    return 0;
  }
  int sa=cfg[0].step, sb=cfg[1].step, ea=cfg[0].en, eb=cfg[1].en;
  CONFIRA(saidas==6 && pinos[ea] && pinos[eb]);
  contarB();
  cmd("SAGA GIRO 1 A 90000\n"); t(120);
  CONFIRA(passo[sa]==0 && passo[sb]==0);
  cmd("SAGA ZERO 2\n");
  CONFIRA(pinos[ea] && pinos[eb]);
  cmd("SAGA GIRO 3 A 90000\n");
  for(int k=0;k<21;++k) {t(199);cmd("SAGA PING 3\n");}
  CONFIRA(passo[sa]==400 && passo[sb]==0 && !pinos[ea] && pinos[eb]);
  cmd("SAGA MOVE 4 0 -90000\n");t(110);
  CONFIRA(passo[sa]>400 && passo[sb]>0 && !pinos[eb]);
  cmd("SAGA STOP 5\n");
  uint32_t pa=passo[sa],pb=passo[sb];
  cmd("SAGA MOVE 6 0 0\n");t(115);
  CONFIRA(pinos[ea] && pinos[eb] && pa==passo[sa] && pb==passo[sb]);
  cmd("SAGA ZERO 7\nSAGA MOVE 8 90000 90001\n");t(115);
  CONFIRA(pinos[ea] && pinos[eb] && pa==passo[sa] && pb==passo[sb]);
  cmd("SAGA ZERO 9\nSAGA MOVE 10 90000 90000\n");
  for(int i=0;i<4;i++) {t(200);cmd("SAGA PING 11\n");}
  CONFIRA(pinos[ea] && pinos[eb] && passo[sa]-pa<76 && passo[sa]>pa);
  t(110);  // Garantir que a telemetria da falha foi enviada antes do proximo ZERO.
  cmd("SAGA ZERO 12\nSAGA GIRO 13 B -45000\n");t(30);
  pinos[cfg[0].superior]=1;
  pb=passo[sb]; t(110);
  CONFIRA(pb==passo[sb] && pinos[ea] && pinos[eb]);
  cmd("SAGA ZERO 14\n");
  pinos[cfg[0].superior]=0;
  cmd("SAGA GIRO 15 B 45000\n");t(120);
  CONFIRA(pb==passo[sb] && pinos[eb]);
  cmd("SAGA ZERO 16\nSAGA GIRO 17 B 45000\n");t(20);
  cmd("SAGA MOVE 18 0 0\n"); t(120);
  CONFIRA(pinos[ea] && pinos[eb]);
  cmd("SAGA ZERO 19\n"); tempo+=30001;
  cmd("SAGA GIRO 20 B 45000\n"); t(120);
  CONFIRA(pinos[ea] && pinos[eb]);
  cmd("SAGA ZERO 21\nSAGA MOVE 22 0 -1x\n");t(120);
  CONFIRA(pinos[ea] && pinos[eb]);
  cmd("SAGA ZERO 23\nSAGA MOVE 24 90000 90000\n");
  cmd("SAGA GIRO 999999999999999999 A 0\n");t(120);
  CONFIRA(pinos[ea] && pinos[eb]);
  cmd("SAGA ZERO 25\nSAGA GIRO 26 A 90000\n");
  cmd("SAGA MOV");t(280);
  CONFIRA(pinos[ea] && pinos[eb]);
  cmd("E 27 0 0\n");
  t(6);
  return 0;
}
"""


# O runner Windows do GitHub fornece MinGW no PATH. Preserve a escolha local explícita.
_CXX = os.environ.get("SAGA_TEST_CXX")
if not _CXX and os.environ.get("GITHUB_ACTIONS") == "true":
    _CXX = shutil.which("g++") or shutil.which("clang++")


@skipUnless(_CXX, "Defina SAGA_TEST_CXX para o ensaio C++ no computador.")
class Sketch(TestCase):
    def executar(self, perfil):
        cxx = Path(_CXX)
        self.assertTrue(cxx.is_absolute() and cxx.is_file())
        with TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            (raiz / "driver").mkdir()
            (raiz / "Arduino.h").write_text(_ARDUINO, encoding="utf-8")
            (raiz / "driver/gpio.h").touch()
            (raiz / "Wire.h").touch()
            (raiz / "teste.cpp").write_text(fw.gerar(perfil) + _TESTE, encoding="utf-8")
            exe = raiz / ("teste.exe" if os.name == "nt" else "teste")
            cmd = [str(cxx)]
            if cxx.stem.lower() == "zig":
                cmd.extend(["c++", "-nostdlib++"])
            # Uma instalação limpa do Zig também compila as bibliotecas de suporte.
            subprocess.run(cmd + ["-std=c++17", "-I.", "teste.cpp", "-o", str(exe)],
                           cwd=raiz, check=True, timeout=480)
            saida = subprocess.check_output([str(exe)], cwd=raiz, timeout=10)
        quadros = []
        # O relógio pode parar no meio do último pacote. O receptor só aceita LF.
        for linha in saida.split(b"\n")[:-1]:
            interpretar_quadro(linha)
            quadro = json.loads(linha)
            self.assertEqual(quadro["perfil"], fw.codigo_perfil(perfil))
            quadros.append(quadro)
        self.assertTrue(quadros)
        return quadros

    def test_movimentos_e_travas(self):
        p = fw.perfil_padrao()
        p.update(motores=True, mpu6050=True)
        p["A"].update(sensor="analogico", ganho=0.5, offset=-1)
        p["B"].update(sensor="pulsos")
        quadros = self.executar(p)
        self.assertEqual(quadros[0]["A"]["bruto"], 2048)
        self.assertEqual(quadros[0]["A"]["v"], 1023)
        self.assertEqual(quadros[0]["B"]["p"], 1)
        self.assertEqual(quadros[0]["B"]["g"], [0, 0, 1])
        self.assertEqual({q["motor"]["erro"] for q in quadros}, set(fw.ERROS))
        self.assertTrue(any(q["motor"]["a"] == 90000 for q in quadros))

    def test_passivo(self):
        p = fw.perfil_torre()
        p["A"].update(sensor="digital")
        for quadro in self.executar(p):
            self.assertNotIn("motor", quadro)
            self.assertEqual(quadro["A"]["bruto"], 0)
            self.assertIsNone(quadro["A"]["min"])
            self.assertEqual(quadro["A"]["g"], [0, 0, 1])
