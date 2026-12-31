"""Use o Python associado a .pyw. Não testa outros interpretadores."""
import sys
sys.dont_write_bytecode = True
from iniciar_saga import iniciar

if __name__ == "__main__":
    raise SystemExit(iniciar())
