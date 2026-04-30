SELECT
	* 
FROM
	(
	SELECT
		a.*
	FROM
		(
		SELECT
			'Stock in' data_type,
			s.id id,
			to_char( s.timestamp, 'yyyy-mm-dd HH24:MI' ) data_date,
			s.shop_id data_shop_id,
			sh.code data_shop,
			sd.barcode data_barcode,
			sd.qty data_qty,
			'1' data_seq,
			sd.product_id data_product_id,
			st.fullname data_staff,
			NULL data_to_shop_id,
			NULL data_to_shop,
			NULL data_receive_staff,
			NULL data_return_status,
			s.remark data_remark,
			NULL private_remark,
			s.ref_inv data_invoice,
			NULL data_price,
			sd.cost,
			'-' AS company_name,
			NULL AS data_datesell 
		FROM
			stock_in s
			INNER JOIN stockin_detail sd ON sd.stockin_id = s.id
			INNER JOIN shop sh ON sh.id = s.shop_id
			INNER JOIN staff st ON s.staff_id = st.id 
		WHERE
			sd.barcode = '97509274'
            AND sd.qty_yn ='Y'
        UNION ALL
		SELECT
			'SellTranfer' data_type,
			s.id id,
			to_char( s.system_date, 'yyyy-mm-dd HH24:MI' ) data_date,
			t.FROM_SHOP_ID data_shop_id,
			sh1.code data_shop,
			sd.barcode data_barcode,
			sd.qty *- 1 data_qty,
			'2' data_seq,
			sd.product_id data_product_id,
			st.fullname data_staff,
			s.SHOP_ID data_to_shop_id,
			sh.code data_to_shop,
			NULL data_receive_staff,
			NULL data_return_status,
			s.REMARK data_remark,
			s.private_remark private_remark,
			NULL data_invoice,
			s.total_amount data_price,
			sd.cost,
			c.name,
			to_char( s.sell_date, 'yyyy-mm-dd HH24:MI' ) AS data_datesell 
		FROM
			sell s
			INNER JOIN sell_detail sd ON sd.sell_id = s.id
			INNER JOIN TRANSFER t ON t.FOR_SELL_ID = s.id
			INNER JOIN shop sh ON sh.id = s.shop_id
			INNER JOIN shop sh1 ON sh1.id = t.FROM_SHOP_ID
			INNER JOIN staff st ON s.SALES_STAFF_ID = st.id
			INNER JOIN COMPANY c ON c.ID = s.COMPANY_ID 
		WHERE
			sd.barcode = '97499445'
            AND sd.qty_yn ='Y'
        UNION ALL
		SELECT
			'SellNormal' data_type,
			s.id id,
			to_char( s.system_date, 'yyyy-mm-dd HH24:MI' ) data_date,
			s.shop_id data_shop_id,
			sh.code data_shop,
			sd.barcode data_barcode,
			sd.qty *- 1 data_qty,
			'2' data_seq,
			sd.product_id data_product_id,
			st.fullname data_staff,
			NULL data_to_shop_id,
			NULL data_to_shop,
			NULL data_receive_staff,
			NULL data_return_status,
			s.REMARK data_remark,
			s.private_remark private_remark,
			NULL data_invoice,
			s.total_amount data_price,
			sd.cost,
			c.name,
			to_char( s.sell_date, 'yyyy-mm-dd HH24:MI' ) AS data_datesell 
		FROM
			sell s
			INNER JOIN sell_detail sd ON sd.sell_id = s.id
			left JOIN TRANSFER t ON t.FOR_SELL_ID = s.id
			INNER JOIN shop sh ON sh.id = s.shop_id
			INNER JOIN staff st ON s.SALES_STAFF_ID = st.id
			INNER JOIN COMPANY c ON c.ID = s.COMPANY_ID 
		WHERE
			sd.barcode = '97509274' 
			AND t.id is null
            AND sd.qty_yn ='Y'
		UNION ALL
		SELECT
			'Return' data_type,
			s.id id,
			to_char( s.return_date, 'yyyy-mm-dd HH24:MI' ) data_date,
			s.shop_id data_shop_id,
			sh.code data_shop,
			sd.barcode data_barcode,
			sd.qty data_qty,
			'3' data_seq,
			sd.product_id data_product_id,
			st.fullname data_staff,
			NULL data_to_shop_id,
			NULL data_to_shop,
			NULL data_receive_staff,
			s.return_status data_return_status,
			s.remark data_remark,
			NULL private_remark,
			NULL data_invoice,
			s.amount_winspeed data_price,
			sd.cost,
			c.name,
			NULL AS data_datesell 
		FROM
			returnx s
			INNER JOIN returnx_detail sd ON sd.return_id = s.id
			INNER JOIN shop sh ON sh.id = s.shop_id
			INNER JOIN staff st ON s.return_staff = st.id
			INNER JOIN sell sl ON sl.id = s.sell_id
			INNER JOIN COMPANY c ON c.ID = sl.COMPANY_ID 
		WHERE
			sd.barcode = '97509274' 
            AND sd.qty_yn ='Y'
		UNION ALL
		SELECT
			'Transfer_IN' data_type,
			s.id id,
			to_char( s.trans_date, 'yyyy-mm-dd HH24:MI' ) data_date,
			s.to_shop_id data_shop_id,
			sp.code data_shop,
			sd.barcode data_barcode,
			sd.qty data_qty,
			'4' data_seq,
			sd.product_id data_product_id,
			st.fullname data_staff,
			s.from_shop_id data_to_shop_id,
			'(รับจาก)' || sh.code data_to_shop,
			tt.fullname data_receive_staff,
			NULL data_return_status,
			s.remark data_remark,
			NULL private_remark,
			NULL data_invoice,
			NULL data_price,
			sd.cost,
			'-',
			NULL AS data_datesell 
		FROM
			transfer s
			INNER JOIN transfer_detail sd ON sd.transfer_id = s.id
			INNER JOIN shop sh ON sh.id = s.from_shop_id
			INNER JOIN shop sp ON sp.id = s.to_shop_id
			INNER JOIN staff st ON s.trans_staff = st.id
			INNER JOIN staff tt ON s.receive_staff = tt.id 
		WHERE
			sd.barcode = '97509274'
			AND s.FOR_SELL_ID is NULL 
            AND sd.qty_yn ='Y'
        UNION ALL
		SELECT
			'Transfer_OUT' data_type,
			s.id id,
			to_char( s.trans_date, 'yyyy-mm-dd HH24:MI' ) data_date,
			s.from_shop_id data_shop_id,
			sh.code data_shop,
			sd.barcode data_barcode,
			sd.qty *-1 data_qty,
			'5' data_seq,
			sd.product_id data_product_id,
			st.fullname data_staff,
			s.to_shop_id data_to_shop_id,
			'(ส่งให้)' || sp.code data_to_shop,
			tt.fullname data_receive_staff,
			NULL data_return_status,
			s.remark data_remark,
			NULL private_remark,
			NULL data_invoice,
			NULL data_price,
			sd.cost,
			'-',
			NULL AS data_datesell 
		FROM
			transfer s
			INNER JOIN transfer_detail sd ON sd.transfer_id = s.id
			INNER JOIN shop sh ON sh.id = s.from_shop_id
			INNER JOIN shop sp ON sp.id = s.to_shop_id
			INNER JOIN staff st ON s.trans_staff = st.id
			INNER JOIN staff tt ON s.receive_staff = tt.id 
		WHERE
			sd.barcode = '97499445'
			AND s.FOR_SELL_ID is NULL
            AND sd.qty_yn ='Y'
		) a 
	) 
WHERE 
data_shop = 'RJA' 
ORDER BY
	data_seq,
	data_BARCODE,
	data_date 
ASC