/** Build a small, uncompressed XLSX locally. All user text is stored as inline strings. */
function pack(files){
 const enc=new TextEncoder(),parts=[],directory=[]
 const u16=n=>Uint8Array.of(n,n>>>8),u32=n=>Uint8Array.of(n,n>>>8,n>>>16,n>>>24)
 let offset=0,size=0
 for(const [path,xml] of Object.entries(files)){
   const name=enc.encode(path),bytes=enc.encode(xml)
   let crc=-1
   for(const byte of bytes){
     crc^=byte
     for(let i=0;i<8;i++)crc=(crc>>>1)^((crc&1)?0xedb88320:0)
   }
   const header=[u16(20),u16(0),u16(0),u16(0),u16(33),u32(~crc),u32(bytes.length),u32(bytes.length),u16(name.length),u16(0)]
   parts.push(u32(0x04034b50),...header,name,bytes)
   directory.push(u32(0x02014b50),u16(20),...header,u16(0),u16(0),u16(0),u32(0),u32(offset),name)
   size+=46+name.length
   offset+=30+name.length+bytes.length
 }
 const count=Object.keys(files).length
 return new Blob([...parts,...directory,u32(0x06054b50),u32(0),u16(count),u16(count),u32(size),u32(offset),u16(0)],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})
}
export function summaryWorkbook(rows){
 const ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
 const rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
 const links=(type,target)=>'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="'+rel+'/'+type+'" Target="'+target+'"/></Relationships>'
 const cell=v=>typeof v==='number'?'<c><v>'+v+'</v></c>':'<c t="inlineStr"><is><t>'+String(v??'').replace(/[\x00-\x1f]/g,' ').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')+'</t></is></c>'
 return pack({
  '[Content_Types].xml':'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
  '_rels/.rels':links('officeDocument','xl/workbook.xml'),
  'xl/workbook.xml':'<workbook xmlns="'+ns+'" xmlns:r="'+rel+'"><sheets><sheet name="Presence report" sheetId="1" r:id="rId1"/></sheets></workbook>',
  'xl/_rels/workbook.xml.rels':links('worksheet','worksheets/sheet1.xml'),
  'xl/worksheets/sheet1.xml':'<worksheet xmlns="'+ns+'"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="1" width="37" customWidth="1"/><col min="2" max="2" width="65" customWidth="1"/></cols><sheetData>'+rows.map(row=>'<row>'+row.map(cell).join('')+'</row>').join('')+'</sheetData></worksheet>'
 })
}
