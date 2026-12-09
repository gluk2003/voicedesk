# Данные и модели

## MINDS-14

Автор и издатель: PolyAI. Набор **MINDS-14: Multilingual Intent Detection from Speech**.
Источник: https://huggingface.co/datasets/PolyAI/minds14
Статья: https://aclanthology.org/2021.emnlp-main.591/
Лицензия: **Creative Commons Attribution 4.0 International (CC BY 4.0)**,
https://creativecommons.org/licenses/by/4.0/.

Использована конфигурация `ru-RU`, revision `40ce77cb32a384e4d50a568e1ec39ac804019d33`.
`data/splits.json` содержит выбранные тексты и метки с новым разбиением;
`data/samples/` содержит шесть неизменённых аудиозаписей из тестового разбиения.
Изменения: удалены дубли нормализованного текста, сформированы train/validation/test,
добавлены русские названия категорий и номера примеров. Происхождение каждой
записи сохранено через `row_id`; аудиосигнал не изменён. Лицензия на эти материалы
остаётся CC BY 4.0. PolyAI не связан с этим учебным сервисом и не одобрял его.

## Whisper small

Исходная модель: OpenAI Whisper small, https://huggingface.co/openai/whisper-small,
лицензия MIT. Реализация и лицензия: https://github.com/openai/whisper/blob/main/LICENSE.
Конверсия CTranslate2: Systran/faster-whisper-small,
https://huggingface.co/Systran/faster-whisper-small,
revision `536b0662742c02347bc0e980a01041f333bce120`, лицензия MIT.
Веса загружаются напрямую из исходного репозитория в Docker volume при первом запуске;
в Git они не включены. Используется inference INT8 на CPU, без дообучения.

Зависимости проекта сохраняют собственные лицензии. Проверенные версии приведены
в requirements-файлах и снимках среды в `results/`.
