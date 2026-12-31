"""Desativado de propósito.

Este era o robô antigo das imagens. Ele foi juntado ao bot.py (modelo C:
imagens + resumo opcional do Gemini) e o workflow que roda de verdade é o
noticias.yml, que executa o bot.py.

O agendador.yml antigo continua chamando este arquivo, mas a integração do
GitHub não tem permissão para editar arquivos de workflow, então este
arquivo virou um "nada a fazer": ele só avisa e termina, sem postar.
Assim não há dois robôs postando no mesmo canal.

Limpeza final (manual, na página do GitHub): apagar o agendador.yml e
este arquivo, e renomear o noticias.yml se quiser.
"""

if __name__ == "__main__":
    print("bot_autorespost desativado: o robo unico e o bot.py (modelo C). Nada postado.")
