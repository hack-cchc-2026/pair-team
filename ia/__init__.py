"""El modelo entiende y redacta. El código decide. Todas las llamadas pasan por ia.llamar.
La red para preguntas que las reglas no reconocen (ESPEC §23.6) está en ia.intencion.clasificar."""
from .llamar import calentar, estado, llamar

__all__ = ["calentar", "estado", "llamar"]
