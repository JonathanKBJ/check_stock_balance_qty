สรุปการทำงานของฟังก์ชัน savePickSpareReturn
ฟังก์ชันนี้ทำหน้าที่บันทึกการรับคืนอะไหล่จากช่างกลับเข้าสู่ระบบ โดยทำงานภายใต้ Database Transaction เพื่อความถูกต้องของข้อมูล (ถ้าเสียจุดเดียวจะ Rollback ทั้งหมด)

1. การเตรียมข้อมูลและตรวจสอบพนักงาน (Preparation & Validation)
ดึงข้อมูลพนักงาน: ระบบจะนำ staffid (ผู้ทำรายการ) และ request_staff_id (ช่างที่คืน) ไปตรวจสอบในตาราง STAFF เพื่อเอา ID ภายในของ Oracle
ตรวจสอบความถูกต้อง: หากไม่พบพนักงานคนใดคนหนึ่ง ระบบจะหยุดทำงานและแจ้ง Error GET STAFF ERROR
2. การสร้างข้อมูลหัวเอกสาร (Header - PICK_SPARE_RETURN)
รันเลขที่เอกสาร: เรียกฟังก์ชันเพื่อเจนเลข return_code ใหม่ (รูปแบบ SPR + ปีเดือน + ลำดับ)
เจน ID หลัก: ดึงค่า ID ถัดไปจาก Sequence สำหรับใช้เป็น Primary Key
บันทึก Header: บันทึกข้อมูลลงตาราง PICK_SPARE_RETURN ประกอบด้วย:
ID, CODE, RETURN_STAFF_ID, REQUEST_STAFF_ID, SHOP_ID, RETURN_DATE, REMARK
3. การจัดการรายการสินค้า (Details - PICK_SPARE_RETURN_DETAIL)
วนลูปข้อมูลสินค้าใน productAdd เพื่อทำรายการทีละชิ้น:

บันทึกรายละเอียด:
เจน detail_id จาก Sequence
บันทึกข้อมูลลงตาราง PICK_SPARE_RETURN_DETAIL (เชื่อมกับ ID ของ Header)
ตรวจสอบยอดสต๊อกที่ช่างถืออยู่ (Inventory Check):
ไปดึงข้อมูลจากตาราง TECHNICIAN_HOLD_SPARE โดยใช้ Barcode, ช่าง, และ สาขา
คำนวณยอดคงเหลือ: (จำนวนที่เบิกไป - จำนวนที่ใช้ไปแล้ว) - จำนวนที่กำลังจะคืน
Validation: หากยอดที่คืน มากกว่า ยอดที่ช่างถืออยู่ (ทำให้ยอดติดลบ) จะหยุดทำงานทันทีและแจ้ง Error check TechnicianHoldReturn ERROR
4. การตัดยอดสต๊อกช่าง (Update Inventory)
หากตรวจสอบผ่าน ระบบจะทำการ Update ตาราง TECHNICIAN_HOLD_SPARE
Action: ลดค่าในฟิลด์ QTY (จำนวนที่ถือครอง) ลงตามจำนวนที่คืน และอัปเดตข้อมูลผู้แก้ไข/วันที่แก้ไข
5. การสิ้นสุดรายการ (Commit)
หากทำทุกขั้นตอนสำเร็จ ระบบจะทำการ Commit ข้อมูลทั้งหมดลงฐานข้อมูล
หากเกิด Error ในขั้นตอนใดขั้นตอนหนึ่ง ระบบจะทำการ Rollback เพื่อให้ข้อมูลกลับไปสู่สถานะก่อนเริ่มทำรายการ
ข้อมูลที่ต้องเตรียมสำหรับสคริปต์
Staff IDs: ต้องแมป MySQL Staff ID เป็น Oracle Staff ID ให้ถูกต้อง
Shop ID: รหัสสาขาที่ทำรายการ
Product List: รายการ Barcode และจำนวนที่ต้องการคืน
Sequences: ต้องมีการเรียกใช้ Sequence ของ PICK_SPARE_RETURN และ DETAIL เพื่อป้องกัน ID ซ้ำกันในระบบฐานข้อมูล