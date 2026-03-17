import asyncio
import logging
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State

from database import WarehouseDB

# Вставь сюда токен твоего бота от @BotFather
BOT_TOKEN = "8527395439:AAEj9EhLAk7YyYNf2W92UAmivVvWkht7bvM"

# Инициализация
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
db = WarehouseDB()

# --- Настройка клавиатур ---
main_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="➕ Добавить товар"), KeyboardButton(text="📦 Остатки")],
        [KeyboardButton(text="📉 Оформить продажу"), KeyboardButton(text="📜 История продаж")]
    ],
    resize_keyboard=True
)

def get_cancel_kb():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Отмена")]],
        resize_keyboard=True
    )

# --- Машины состояний (FSM) ---
class AddProductFSM(StatesGroup):
    name = State()
    price = State()
    quantity = State()

class SellProductFSM(StatesGroup):
    name = State()
    quantity = State()

# --- Базовые обработчики ---
@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "👋 Добро пожаловать в систему мини-учета склада!\nВыберите действие в меню ниже.",
        reply_markup=main_kb
    )

@dp.message(F.text.lower() == "отмена")
async def cancel_handler(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Действие отменено.", reply_markup=main_kb)

# --- 1. Просмотр остатков ---
@dp.message(F.text == "📦 Остатки")
async def show_stock(message: Message):
    products = await db.get_all_products()
    if not products:
        await message.answer("Склад пуст. 🕸️")
        return

    # Формируем аккуратный список
    text = "<b>Текущие остатки на складе:</b>\n\n"
    for p_id, name, price, qty in products:
        text += f"▪️ <b>{name}</b> | {qty} шт. | {price} сум./шт.\n"
    
    # parse_mode="HTML" позволяет использовать теги <b> и <i>
    await message.answer(text, parse_mode="HTML")

# --- 2. Добавление товара (FSM) ---
@dp.message(F.text == "➕ Добавить товар")
async def add_start(message: Message, state: FSMContext):
    await state.set_state(AddProductFSM.name)
    await message.answer("Введите название товара:", reply_markup=get_cancel_kb())

@dp.message(AddProductFSM.name)
async def add_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text)
    await state.set_state(AddProductFSM.price)
    await message.answer("Введите цену товара (число):")

@dp.message(AddProductFSM.price)
async def add_price(message: Message, state: FSMContext):
    try:
        price = float(message.text.replace(',', '.'))
        await state.update_data(price=price)
        await state.set_state(AddProductFSM.quantity)
        await message.answer("Введите количество (целое число):")
    except ValueError:
        await message.answer("Ошибка! Пожалуйста, введите корректное число для цены.")

@dp.message(AddProductFSM.quantity)
async def add_quantity(message: Message, state: FSMContext):
    try:
        quantity = int(message.text)
        data = await state.get_data()
        
        # Сохраняем в БД
        await db.add_or_update_product(data['name'], data['price'], quantity)
        
        await state.clear()
        await message.answer(
            f"✅ Товар <b>{data['name']}</b> успешно добавлен/обновлен!", 
            reply_markup=main_kb, parse_mode="HTML"
        )
    except ValueError:
        await message.answer("Ошибка! Пожалуйста, введите целое число.")

# --- 3. Оформление продажи (FSM) ---
@dp.message(F.text == "📉 Оформить продажу")
async def sell_start(message: Message, state: FSMContext):
    # Сначала покажем список товаров, чтобы было удобно копировать название
    products = await db.get_all_products()
    if not products:
        await message.answer("На складе нет товаров для продажи.")
        return

    text = "Доступные товары:\n" + "\n".join([f"- {p[1]}" for p in products])
    await message.answer(text)
    
    await state.set_state(SellProductFSM.name)
    await message.answer("Введите точное название товара для продажи:", reply_markup=get_cancel_kb())

@dp.message(SellProductFSM.name)
async def sell_name(message: Message, state: FSMContext):
    product = await db.get_product_by_name(message.text)
    if not product:
        await message.answer("Товар с таким названием не найден. Попробуйте еще раз или нажмите 'Отмена'.")
        return

    await state.update_data(name=product[1]) # product[1] это name
    await state.set_state(SellProductFSM.quantity)
    await message.answer(f"Сколько единиц товара '<b>{product[1]}</b>' продаем? (Доступно: {product[3]})", parse_mode="HTML")

@dp.message(SellProductFSM.quantity)
async def sell_quantity(message: Message, state: FSMContext):
    try:
        qty_to_sell = int(message.text)
        if qty_to_sell <= 0:
            raise ValueError

        data = await state.get_data()
        name = data['name']
        
        # Обращение к БД для проведения транзакции
        success, msg = await db.sell_product(name, qty_to_sell)
        
        await state.clear()
        await message.answer(msg, reply_markup=main_kb)

    except ValueError:
        await message.answer("Пожалуйста, введите положительное целое число.")


# --- 4. История продаж ---
@dp.message(F.text == "📜 История продаж")
async def show_history(message: Message):
    history = await db.get_sales_history(limit=5) # Показываем последние 5 операций
    if not history:
        await message.answer("История продаж пока пуста. 📭")
        return

    text = "<b>Последние операции:</b>\n\n"
    for product_name, quantity, price, total_sum, sale_date in history:
        # Форматируем дату (убираем миллисекунды, если есть)
        date_str = sale_date.split('.')[0] 
        text += (
            f"📅 <i>{date_str}</i>\n"
            f"🛒 <b>{product_name}</b>\n"
            f"└ {quantity} шт. x {price} сум. = <b>{total_sum} сум.</b>\n\n"
        )
    
    await message.answer(text, parse_mode="HTML")

# --- Запуск бота ---
async def main():
    logging.basicConfig(level=logging.INFO)
    # Инициализируем БД перед запуском бота
    await db.init_db()
    
    # Запуск поллинга
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())