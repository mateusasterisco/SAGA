"""Agenda local. Só cancela os identificadores registrados pelo próprio componente."""

def observar_escrita(widget, variavel, acao):
    """Remova somente o observador deste widget quando o Tk o destruir."""
    token = variavel.trace_add("write", acao)

    def soltar(evento):
        if evento.widget is widget:
            variavel.trace_remove("write", token)

    widget.bind("<Destroy>", soltar, add="+")
    return token


class AgendaTk:
    def __init__(self, dono):
        self.dono = dono
        self.fechada = False
        self._ids = {}
        dono.bind("<Destroy>", self._destruir, add="+")

    def _destruir(self, evento):
        if evento.widget is self.dono:
            self.fechar()

    def pendente(self, chave):
        return chave in self._ids

    def agendar(self, chave, acao, ms=None):
        """Agrupa pedidos de mesma chave até o início do callback."""
        if self.fechada:
            return None
        if chave in self._ids:
            return self._ids[chave]

        def executar():
            # Desvincule ANTES da chamada. A ação pode pedir o próximo quadro.
            if self._ids.get(chave) != identificador:
                return
            del self._ids[chave]
            if not self.fechada:
                acao()

        if ms is None:
            identificador = self.dono.after_idle(executar)
        else:
            identificador = self.dono.after(ms, executar)
        self._ids[chave] = identificador
        return identificador

    def cancelar(self, chave):
        identificador = self._ids.pop(chave, None)
        if identificador is not None:
            self.dono.after_cancel(identificador)

    def fechar(self):
        if self.fechada:
            return
        self.fechada = True
        for chave in tuple(self._ids):
            self.cancelar(chave)
