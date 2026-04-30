SELECT
	ss.ID,
	ss.PRODUCT_ID,
	ss.COMPANY_ID,
	ss.SHOP_ID,
	sh.code as data_shop,
	ss.DATE_IN,
	ss.PARENT_ID,
	ss.REF_ID,
	ss.REF_MASTER,
	ss.BARCODE,
	ss.SERIAL,
	ss.SPEC,
	ss.COST,
	ss.PRICE,
	ss.VAT,
	ss.STATUS,
	ss.QTY,
	ss.QTY_YN 
FROM
	STOCK_SHOP ss
	INNER JOIN	shop sh ON sh.id = ss.shop_id
    WHERE BARCODE = '%s' AND sh.code = '%s'