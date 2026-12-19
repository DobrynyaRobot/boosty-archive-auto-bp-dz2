"""Small, explicitly bounded topic disambiguation for the public catalogue."""
import re
from engine import retrieve

OPTIONS = (
    ('team', 'Общение в команде', 'Где обсуждают общение в команде?'),
    ('about', 'Самопрезентация', 'Где обсуждают самопрезентацию?'),
    ('technical', 'Код и фреймворки', 'Где спорят про фреймворки?'),
)
TOPIC = re.compile(r'навык(?:и|ах|ов|ам|ами)?')
TECHNICAL = re.compile(r'техническ(?:ие|их|им|ими)')
GENERIC_WORDS = set((
    'где говорили говорит говорят обсуждали обсуждает обсуждают рассказывали рассказывают '
    'найди найти покажи расскажи про о об какие главы главе глава глав есть тема темы '
    'интересуют меня в архиве пожалуйста говорил сказано упоминают упоминали упоминаются '
    'упоминались говорилось были нужные нужны нужная'
).split())

def choices(question, scope):
    words = re.findall(r'[а-яёa-z0-9]+', question.casefold())
    if not any(TOPIC.fullmatch(w) for w in words):
        return []
    rest = [w for w in words if not TOPIC.fullmatch(w) and w not in GENERIC_WORDS]
    if any(not TECHNICAL.fullmatch(w) for w in rest):
        return []
    options = [o for o in OPTIONS if not rest or o[0] == 'technical']
    return [dict(id=key, label=label, query=query)
            for key,label,query in options if retrieve(query,scope)]
