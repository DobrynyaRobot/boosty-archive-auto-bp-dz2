"""A12 учебный стенд: утверждения только из условной карточки, без доступа к архиву."""
SNAPSHOT = {
    'case_id':'TRAIN-A12-01',
    'kind':'Учебная карточка, не событие рабочего архива',
    'initial':'В тесте синхронизация не продвинулась. Код ответа не указан.',
    'question':'Какой результат у последней попытки в тестовом журнале?',
    'options':[
        {'id':'auth','label':'Ошибка доступа'},
        {'id':'timeout','label':'Истекло время ожидания'},
        {'id':'unknown','label':'Код неизвестен'},
    ],
}

def assess(observation):
    if observation == 'auth':
        return {'state':'review_plan','source':'Выбранный признак: ошибка доступа.',
                'assessment':'Проверить авторизацию. По этому признаку нельзя сказать, что учётные данные неверны.',
                'plan':'Оператор сверяет состояние подключения и решает, нужен ли ручной повтор.'}
    if observation == 'timeout':
        return {'state':'review_plan','source':'Выбранный признак: истекло время ожидания.',
                'assessment':'В тестовой записи не хватило времени на ответ. Причина задержки неизвестна.',
                'plan':'Оператор сверяет этап и длительность попытки, затем решает, нужен ли ручной повтор.'}
    if observation == 'unknown':
        return {'state':'needs_evidence','source':'Код ответа не подтверждён.',
                'assessment':'Причину назвать нельзя.',
                'plan':'Получить результат последней попытки. До этого план повтора не подтверждается.'}
    raise ValueError('Неизвестный вариант')

def decide(observation, decision):
    if assess(observation)['state']!='review_plan' or decision not in ('approve','decline'):
        raise ValueError('Сначала нужен проверяемый признак')
    if decision=='approve':
        text='Учебный план принят на этой странице. Действия в архиве не запускались.'
    else:
        text='Учебный план отклонён. Действия в архиве не запускались.'
    return {'state':decision,'message':text,'case_id':SNAPSHOT['case_id'],'actions_executed':0}
