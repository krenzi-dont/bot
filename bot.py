import time
from unittest import expectedFailure
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes
from telegram.error import TimedOut
import datetime
import os  # Добавляем этот модуль для работы с переменными

tasks = {}

# Функция безопасной отправки
async def safe_reply(update, text):
    try: 
        await update.message.reply_text(text)
    except TimedOut:
        print(f'Сообщение не отправлено - таймут: {text}')

async def safe_send(bot, chat_id, text):
    try: 
        await bot.send_message(chat_id, text)
    except TimedOut:
        print(f'Напоминание не отправлено - таймаут: {text}')

# Стартовая команда
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await safe_reply(update,
        'Привет! Я бот-напоминалка.\n'
        'Добавляй задачи с датой и временем: /add <текст задачи> <DD.MM.YYYY> <HH:MM> (по времени компьютера)\n'
        'Список задач: /list\n'
        'Удалить задачу: /delete <номер>\n'
        'Редактировать задачу: /edit <номер> <новый текст задачи> <DD.MM.YYYY> <HH:MM>'         
    )

# Добавление задач
async def add_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id not in tasks:
        tasks[chat_id] = []

    if len(context.args) < 3:
        await safe_reply(update, "Используй формат: /add <текст задачи> <DD.MM.YYYY> <HH:MM>")
        return

    date_str = context.args[-2]
    time_str = context.args[-1]
    task_text = " ".join(context.args[:-2])

    try:
        task_date = datetime.datetime.strptime(date_str, "%d.%m.%Y").date()
        task_time = datetime.datetime.strptime(time_str, "%H:%M").time()
    except ValueError:
        await safe_reply(update, "Неверный формат даты или времени. Используй DD.MM.YYYY и HH:MM.")
        return

    task_info = {"text": task_text, "date": date_str, "time": time_str, "jobs": []}
    tasks[chat_id].append(task_info)
    await safe_reply(update, f"Задача добавлена: {task_text} к {date_str} {time_str} (по времени компьютера)")

    await schedule_reminders(chat_id, task_info, context)

# Функция напоминаний
async def schedule_reminders(chat_id, task_info, context):
    if context.job_queue is None:
        print("JobQueue не подключен")
        return

    now = datetime.datetime.now()
    task_datetime = datetime.datetime.strptime(
        f"{task_info['date']} {task_info['time']}",
        "%d.%m.%Y %H:%M"
    )

    if task_datetime < now:
        return

    remind_1h = task_datetime - datetime.timedelta(hours=1)
    remind_15m = task_datetime - datetime.timedelta(minutes=15)

    if remind_1h > now:
        job_1h = context.job_queue.run_once(
            remind_user,
            (remind_1h - now).total_seconds(),
            data={
                "chat_id": chat_id,
                "task": task_info["text"],
                "text": "Через 1 час:"
            }
        )
        task_info["jobs"].append(job_1h)

    if remind_15m > now:
        job_15m = context.job_queue.run_once(
            remind_user,
            (remind_15m - now).total_seconds(),
            data={
                "chat_id": chat_id,
                "task": task_info["text"],
                "text": "Через 15 минут:"
            }
        )
        task_info["jobs"].append(job_15m)


async def remind_user(context: ContextTypes.DEFAULT_TYPE):
    job_data = context.job.data
    chat_id = job_data["chat_id"]
    task = job_data["task"]
    text_prefix = job_data["text"]
    await safe_send(context.bot, chat_id, f"{text_prefix} {task}")

# список задач
async def list_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id not in tasks or not tasks[chat_id]:
        await safe_reply(update, "У тебя пока нет задач.")
        return
    message = "Твои задачи:\n" + "\n".join(
        f"{i+1}. {t['text']} к {t['date']} {t['time']}" for i, t in enumerate(tasks[chat_id])
    )
    await safe_reply(update, message)

# удаление задач
async def delete_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id not in tasks or not tasks[chat_id]:
        await safe_reply(update, "У тебя пока нет задач.")
        return
    try:
        index = int(context.args[0]) - 1
        removed = tasks[chat_id].pop(index)
        for job in removed.get("jobs", []):
            job.schedule_removal()
        await safe_reply(update, f"Удалено: {removed['text']} к {removed['date']} {removed['time']}")
    except (IndexError, ValueError):
        await safe_reply(update, "Напиши правильный номер задачи после команды /delete")

# редактирование задач
async def edit_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id not in tasks or not tasks[chat_id]:
        await safe_reply(update, "У тебя пока нет задач.")
        return
    if len(context.args) < 4:
        await safe_reply(update, "Используй формат: /edit <номер> <новый текст задачи> <DD.MM.YYYY> <HH:MM>")
        return

    try:
        index = int(context.args[0]) - 1
        task_to_edit = tasks[chat_id][index]
    except (IndexError, ValueError):
        await safe_reply(update, "Неверный номер задачи.")
        return

    # Отменяем старые напоминания
    for job in task_to_edit.get("jobs", []):
        job.schedule_removal()
    task_to_edit["jobs"] = []

    # Парсим новые данные
    date_str = context.args[-2]
    time_str = context.args[-1]
    new_text = " ".join(context.args[1:-2])

    try:
        task_date = datetime.datetime.strptime(date_str, "%d.%m.%Y").date()
        task_time = datetime.datetime.strptime(time_str, "%H:%M").time()
    except ValueError:
        await safe_reply(update, "Неверный формат даты или времени.")
        return

    # Обновляем задачу
    task_to_edit["text"] = new_text
    task_to_edit["date"] = date_str
    task_to_edit["time"] = time_str

    # Планируем новые напоминания
    await schedule_reminders(chat_id, task_to_edit, context)
    await safe_reply(update, f"Задача обновлена: {new_text} к {date_str} {time_str}")



def main():
    try:
        r = requests.get("https://api.telegram.org", timeout=30)
        print("Статус:", r.status_code)
    except Exception as e:
        print("Ошибка сети:", e)
    
    token = os.getenv('BOT_TOKEN') 
    
    if not token:
        print("Ошибка: Переменная BOT_TOKEN не найдена в настройках хостинга!")
        return
    app = ApplicationBuilder().token(token).build()

    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('add', add_task))
    app.add_handler(CommandHandler('list', list_tasks))
    app.add_handler(CommandHandler('delete', delete_task))
    app.add_handler(CommandHandler('edit', edit_task))

    print('Бот запущен')
    app.run_polling()

if __name__ == '__main__':
    main()

