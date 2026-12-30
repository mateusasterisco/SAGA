"""Agrupa os pedidos de desenho de cada figura até o Tk voltar a ficar ocioso."""
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg as _TkAgg
from saga_ciclo_tk import AgendaTk


class CanvasSaga(_TkAgg):
    """Agenda vinculada ao Canvas real. Não altera a classe global do Matplotlib."""
    def __init__(self, *args, **kwargs):
        self._pintando_saga = False
        self._agenda_saga = None
        super().__init__(*args, **kwargs)
        if self._agenda_saga is None:
            self._agenda_saga = AgendaTk(self.get_tk_widget())

    def draw_idle(self, *args, **kwargs):
        if self._pintando_saga:
            return
        if self._agenda_saga is None:
            self._agenda_saga = AgendaTk(self.get_tk_widget())
        self._agenda_saga.agendar("figura", self._pintar_saga)

    def _pintar_saga(self):
        self._pintando_saga = True
        try:
            self.draw()
        finally:
            self._pintando_saga = False
