from decimal import Decimal

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import DateTimeLocalField, DecimalField, FloatField, IntegerField, PasswordField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, Email, EqualTo, InputRequired, Length, NumberRange, Optional, StopValidation, ValidationError
from wtforms.widgets import HiddenInput

from models import taipei_now

STORE_TYPES = ["麵包店", "便當店", "甜點店", "咖啡廳", "超市", "便利商店", "其他"]


def finite_price(form, field):
    if field.data is not None and not field.data.is_finite():
        raise StopValidation("請輸入有效的價格。")
    if field.data is not None and field.data.as_tuple().exponent < -2:
        raise StopValidation("價格最多只能有兩位小數。")


class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=254)])
    password = PasswordField("密碼", validators=[DataRequired(), Length(max=128)])
    submit = SubmitField("登入")


class RegisterForm(LoginForm):
    store_name = StringField("店家名稱", validators=[DataRequired(), Length(max=100)])
    contact_name = StringField("聯絡人", validators=[DataRequired(), Length(max=100)])
    phone = StringField("聯絡電話", validators=[DataRequired(), Length(max=30)])
    store_type = SelectField("店家類型", choices=[SelectChoice(x, x) for x in STORE_TYPES], validators=[DataRequired()])
    address = StringField("店家地址", validators=[DataRequired(), Length(max=255)])
    business_hours = StringField("營業時間", validators=[DataRequired(), Length(max=150)])
    password = PasswordField("密碼", validators=[DataRequired(), Length(min=10, max=128)])
    confirm = PasswordField("確認密碼", validators=[DataRequired(), EqualTo("password", message="兩次密碼不一致")])
    submit = SubmitField("送出註冊")


class PasswordChangeForm(FlaskForm):
    current_password = PasswordField("目前密碼", validators=[DataRequired(), Length(max=128)])
    new_password = PasswordField("新密碼", validators=[DataRequired(), Length(min=10, max=128, message="密碼長度須為 10 至 128 字元")])
    confirm = PasswordField("確認新密碼", validators=[DataRequired(), EqualTo("new_password", message="兩次密碼不一致")])
    submit = SubmitField("更新密碼")


OUTSIDE_TAIWAN = "地圖位置必須在臺灣範圍內。"


class StoreSettingsForm(FlaskForm):
    store_name = StringField("店家名稱", validators=[DataRequired(), Length(max=100)])
    contact_name = StringField("聯絡人", validators=[DataRequired(), Length(max=100)])
    phone = StringField("聯絡電話", validators=[DataRequired(), Length(max=30)])
    store_type = SelectField("店家類型", choices=[SelectChoice(x, x) for x in STORE_TYPES], validators=[DataRequired()])
    address = StringField("店家地址", validators=[DataRequired(), Length(max=255)])
    business_hours = StringField("營業時間", validators=[DataRequired(), Length(max=150)])
    # 由設定頁的小地圖填入；留空代表店家還沒有標示位置。
    latitude = FloatField("緯度", widget=HiddenInput(), validators=[Optional(), NumberRange(21.7, 26.5, OUTSIDE_TAIWAN)])
    longitude = FloatField("經度", widget=HiddenInput(), validators=[Optional(), NumberRange(118, 122.3, OUTSIDE_TAIWAN)])
    submit = SubmitField("儲存店家資料")


class ProductForm(FlaskForm):
    product_name = StringField("商品名稱", validators=[DataRequired(), Length(max=100)])
    category_id = SelectField("商品分類", coerce=int, validators=[InputRequired()])
    description = TextAreaField("商品描述", validators=[DataRequired(), Length(max=3000)])
    image = FileField("商品照片（JPEG、PNG 或 WebP，最大 5 MB）", validators=[FileAllowed(["jpg", "jpeg", "png", "webp"], "僅支援 JPEG、PNG 和 WebP")])
    original_price = DecimalField("原價", places=2, validators=[InputRequired(), finite_price, NumberRange(min=Decimal("0.01"), max=Decimal("99999999.99"))])
    discount_price = DecimalField("優惠價", places=2, validators=[InputRequired(), finite_price, NumberRange(min=Decimal("0"), max=Decimal("99999999.99"))])
    stock = IntegerField("剩餘數量", validators=[InputRequired(), NumberRange(min=0, max=2147483647)])
    expiration_datetime = DateTimeLocalField("有效期限", format="%Y-%m-%dT%H:%M", validators=[InputRequired()])
    sale_end_datetime = DateTimeLocalField("最後販售時間", format="%Y-%m-%dT%H:%M", validators=[InputRequired()])
    submit = SubmitField("儲存商品")

    def validate_discount_price(self, field):
        if (self.original_price.data is not None and self.original_price.data.is_finite()
                and field.data is not None and field.data.is_finite() and field.data > self.original_price.data):
            raise ValidationError("優惠價不得高於原價。")

    def validate_sale_end_datetime(self, field):
        if field.data and self.expiration_datetime.data and field.data > self.expiration_datetime.data:
            raise ValidationError("最後販售時間不得晚於有效期限。")
        if field.data and field.data <= taipei_now():
            raise ValidationError("最後販售時間必須晚於現在。")


class ActionForm(FlaskForm):
    pass
