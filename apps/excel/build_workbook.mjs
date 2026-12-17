import fs from 'node:fs/promises';
import path from 'node:path';
import {Workbook,SpreadsheetFile} from '@oai/artifact-tool';

const [mode,inputPath,outputPath]=process.argv.slice(2);
if(!['template','report'].includes(mode)||!outputPath)throw new Error('mode input-json output-xlsx required');
const data=mode==='report'?JSON.parse(await fs.readFile(inputPath,'utf8')):null;
const wb=Workbook.create();const money='#,##0.00;(#,##0.00);"-"';const integer='#,##0';
function sheet(name,title,width=20){const s=wb.worksheets.add(name);s.showGridLines=false;s.getRange('A1:N80').format.font={name:'Arial',size:10};s.getRange('A1:N80').format.verticalAlignment='center';s.getRange('A1:N80').format.columnWidth=width;if(title){s.getRange('A2').values=[[title]];s.getRange('A2').format.font={bold:true,size:14};}return s;}
function grid(s,start,headers,rows,name){s.getRange(`A${start}`).write([headers,...rows].map(row=>row.map(value=>typeof value==='string'&&value.startsWith('=')?"'"+value:value)));const end=start+rows.length;const last=String.fromCharCode(64+headers.length);s.getRange(`A${start}:${last}${start}`).format={fill:'#243B53',font:{name:'Arial',size:10,bold:true,color:'#FFFFFF'},rowHeight:32,wrapText:true,horizontalAlignment:'center'};if(rows.length){s.tables.add(`A${start}:${last}${end}`,true,name);s.getRange(`A${start+1}:${last}${end}`).format.rowHeight=24;}return end;}
function titleNote(s,text){s.getRange('A3').values=[[text]];s.getRange('A3').format.font={italic:true,color:'#627D98'};}
function link(s,cell,formula){s.getRange(cell).formulas=[[formula]];s.getRange(cell).format.font.color='#008000';}

if(mode==='template'){
  const p=sheet('InputPositions');const c=sheet('InputControl');
  const headers=['position_id','pool_key','representation','as_of','currency','amount_unit','reported_amount','segment','region','source_state','pd','lgd','ead'];
  grid(p,1,headers,[['EXAMPLE-001','EXAMPLE-BOOK','DIRECT_ASSET','2026-10','USD','major',250000,'business','US','CURRENT',null,null,null],['EXAMPLE-002','EXAMPLE-BOOK','DIRECT_ASSET','2026-10','USD','major',0,'business','US','CURRENT',null,null,null],['EXAMPLE-003','EXAMPLE-BOOK-VND','DIRECT_ASSET','2026-10','VND','major',1000000,'retail','VN','CURRENT',null,null,null]],'PortfolioInput');
  p.getRange('A2:M4').format.font.color='#0000FF';p.getRange('G2:G4').setNumberFormat(money);p.getRange('A1:B4').format.columnWidth=24;p.getRange('C1:C4').format.columnWidth=24;p.freezePanes.freezeRows(1);p.freezePanes.freezeColumns(2);
  for(const [column,values] of [['C',['DIRECT_ASSET','SECURITY_POSITION']],['E',['USD','EUR','GBP','VND','TWD']],['F',['major','thousand','million']]])p.getRange(`${column}2:${column}1000`).dataValidation={rule:{type:'list',values}};
  const meta={schema_version:1,dataset_kind:'declared_portfolio',amount_kind:'declared_position_amount',as_of:'2026-10',date_grain:'month',source_namespace:'company-example-v1',source_description:'Example data. Replace with your source.',risk_contract:null,source_lineage:[],visibility:'private',public_release_approved:false};
  grid(c,1,['key','value'],Object.entries(meta).map(([k,v])=>[k,['schema_version','risk_contract','source_lineage','public_release_approved'].includes(k)?JSON.stringify(v):v]),'ImportMetadata');
  c.getRange('A1:A13').format.columnWidth=31;c.getRange('B1:B13').format.columnWidth=45;c.getRange('B2:B13').format.font.color='#0000FF';c.getRange('D1').values=[['Nhập danh mục công ty']];c.getRange('D1').format.font.bold=true;
  c.getRange('D2').write([['Thay 3 dòng EXAMPLE bằng dữ liệu của bạn.'],['Giữ nguyên tên sheet và hàng tiêu đề.'],['Mỗi file dùng cùng as_of và date_grain.'],['Không cộng USD và VND thành một tổng.'],['Giữ PD/LGD/EAD trống khi risk_contract là null.'],['Mã dài và số tiền >15 chữ số: nhập dạng text.'],['InputPositions và InputControl chỉ nhận values, không formulas.'],['Nhập thêm records bằng cách mở rộng Excel Table.'],['Upload XLSX trên trang Exposure; app kiểm tra và tạo version mới.'],['Chỉ hỗ trợ .xlsx; không VBA, external links hoặc Power Query connections.']]);c.getRange('D1:D11').format.columnWidth=80;
}else{
  const {inventory,source_provenance,scenario,ecl,tail,review}=data;const currency=inventory.currencies[0].currency;const total=inventory.currencies[0];
  const summary=sheet('Summary','CreditAtlas portfolio review');const model=sheet('ScenarioModel','Declared expected-loss model');const results=sheet('ResearchResults','Saved research results');const actual=sheet('Inventory','Source portfolio aggregates');const reviews=sheet('Review','Portfolio review notes');const audit=sheet('Audit','Source reconciliation');
  const sourceScope=sheet('SourceScope','Verified source and analytical scope',44);
  summary.tabColor='#243B53';model.tabColor='#486581';actual.tabColor='#E8DCC4';
  sourceScope.tabColor='#D9EAF7';
  const scopeRows=[
    ['Import ID',source_provenance.import_id],['Import receipt SHA-256',source_provenance.receipt_sha256],
    ['Import completed at (UTC)',source_provenance.completed_at],['Import metadata SHA-256',source_provenance.metadata_sha256],
    ['Imported source CSV SHA-256',source_provenance.source_csv_sha256],['Normalized positions SHA-256',source_provenance.positions_sha256],
    ['Import report SHA-256',source_provenance.import_report_sha256],['Dataset kind',source_provenance.dataset_kind],
    ['Amount kind',source_provenance.amount_kind],['Source namespace',source_provenance.source_namespace],
    ['Source description',source_provenance.source_description],['Observation date / grain',`${source_provenance.as_of} / ${source_provenance.date_grain}`],
    ['Export filter',`${source_provenance.currency_scope} currency · ${source_provenance.dimension} dimension`],
    ['Records in selected scope',source_provenance.record_count],['Records across source currencies',source_provenance.all_currency_record_count],
    ['Risk contract',source_provenance.risk_contract===null?'Not declared':JSON.stringify(source_provenance.risk_contract)],
    ['Ownership certified',source_provenance.ownership_certified?'Yes':'No'],['Reported amount is EAD',source_provenance.amount_is_ead?'Yes':'No'],
    ['Visibility',source_provenance.visibility],['Public release approved',source_provenance.public_release_approved?'Yes':'No'],
    ['Interpretation / use limit',source_provenance.scope_warning]
  ];
  grid(sourceScope,5,['Source control','Verified value'],scopeRows,'SourceControls');
  const scopeEnd=5+scopeRows.length;const warningRow=scopeEnd;
  sourceScope.getRange(`A5:A${scopeEnd}`).format.columnWidth=34;sourceScope.getRange(`B5:B${scopeEnd}`).format.columnWidth=100;
  sourceScope.getRange(`A6:B${scopeEnd}`).format.wrapText=true;sourceScope.getRange(`A6:B${scopeEnd}`).format.rowHeight=30;
  sourceScope.getRange('B16').format.rowHeight=68;sourceScope.getRange(`B${warningRow}`).format={fill:'#FFF1CC',font:{bold:true,color:'#7A3E00'},wrapText:true,rowHeight:88};
  sourceScope.getRange('B8').setNumberFormat('yyyy-mm-dd hh:mm:ss');
  const lineageStart=scopeEnd+3;const lineageRows=source_provenance.source_lineage.length?source_provenance.source_lineage.map(row=>[row.path,row.sha256]):[['No upstream lineage objects recorded','']];
  sourceScope.getRange(`A${lineageStart}`).values=[['Pinned upstream source lineage']];sourceScope.getRange(`A${lineageStart}`).format={font:{bold:true,size:12,color:'#243B53'}};
  grid(sourceScope,lineageStart+1,['Project-relative input path','SHA-256'],lineageRows,'SourceLineage');
  sourceScope.getRange(`A${lineageStart+1}:A${lineageStart+1+lineageRows.length}`).format.columnWidth=88;
  sourceScope.getRange(`B${lineageStart+1}:B${lineageStart+1+lineageRows.length}`).format.columnWidth=68;
  sourceScope.getRange(`A${lineageStart+2}:B${lineageStart+1+lineageRows.length}`).format.wrapText=true;
  sourceScope.freezePanes.freezeRows(5);
  titleNote(summary,`${inventory.as_of} · ${currency} · ${inventory.filters.dimension}`);
  grid(summary,5,['Metric','Value'],[['Source observations',total.records],['Reported amount',Number(total.reported_amount_major_exact)],['Source research EL',total.research_el_major_exact===null?'Unavailable':Number(total.research_el_major_exact)],['Zero amounts',total.zero_amount_records],['Source version',inventory.import_id],['Source EL status',total.el_status]],'PortfolioSummary');summary.getRange('A5:A11').format.columnWidth=31;summary.getRange('B5:B11').format.columnWidth=48;summary.getRange('B7:B8').setNumberFormat(money);summary.getRange('B6').setNumberFormat(integer);summary.getRange('B9').setNumberFormat(integer);
  summary.getRange('A14').values=[['Excel model result']];summary.getRange('B14').setNumberFormat(money);summary.getRange('B14').format.font.color='#243B53';summary.getRange('A15').values=[['Scenario selected']];link(summary,'B15',"='ScenarioModel'!B5");summary.getRange('A18').values=[['PD/LGD/EAD and correlation/recovery are declared assumptions.']];summary.getRange('A19').values=[['Editing Excel formulas does not rerun saved Monte Carlo or ECL. Recompute in the app.']];summary.getRange('A20').values=[['Source totals use native currency. No borrower linkage or accounting/capital approval.']];
  const groups=inventory.concentrations;grid(actual,5,['Currency','Dimension','Bucket','Records','Reported amount','Amount share'],groups.map(r=>[r.currency,r.dimension,r.bucket,r.records,Number(r.reported_amount_major_exact),r.amount_share===null?'n.a.':Number(r.amount_share)]),'SourceAggregates');actual.getRange(`D6:D${5+groups.length}`).setNumberFormat(integer);actual.getRange(`E6:E${5+groups.length}`).setNumberFormat(money);actual.getRange(`F6:F${5+groups.length}`).setNumberFormat('0.00%');actual.freezePanes.freezeRows(5);actual.freezePanes.freezeColumns(3);titleNote(actual,inventory.source_namespace);actual.getRange('H5').write([['Source namespace'],[inventory.source_namespace],[''],['Source version'],[inventory.import_id],[''],['Reporting period'],[inventory.as_of]]);actual.getRange('H5:H12').format.columnWidth=48;
  const cases=scenario?.scenarios || [];
  const active=cases.findIndex(s=>s.id==='adverse')+1 || cases.length;
  const labels=cases.map(s=>s.id[0].toUpperCase()+s.id.slice(1));
  model.getRange('A4:B5').values=[['Case number',active||1],['Case selected','Unavailable']];
  model.getRange('B4').format={fill:'#FFF1CC',font:{color:'#0000FF'}};
  const segmentRows=cases.find(s=>s.id==='baseline')?.aggregates.filter(r=>r.dimension==='segment') || [];
  const bottom=14+segmentRows.length;
  const totalRow=Math.max(20,bottom+3);
  if(cases.length){
    const cols=cases.map((_,i)=>String.fromCharCode(67+i));
    const last=cols.at(-1);
    model.getRange('B4').dataValidation={rule:{type:'whole',operator:'between',formula1:1,formula2:cases.length}};
    model.getRange('B5').formulas=[['=CHOOSE(B4,'+cols.map(c=>c+'7').join(',')+')']];
    grid(model,7,['Driver','Active',...labels],[
      ['PD odds multiplier',null,...cases.map(s=>Number(s.pd_odds_multiplier))],
      ['LGD addition',null,...cases.map(s=>Number(s.lgd_addition))],
      ['EAD multiplier',null,...cases.map(s=>Number(s.ead_multiplier))]
    ],'ScenarioDrivers');
    model.getRange('B8:B10').formulas=[8,9,10].map(row=>{
      const cells=cols.map(c=>c+row);
      const counts=cells.map(c=>'COUNT('+c+')');
      return ['=IF(CHOOSE($B$4,'+counts.join(',')+')=1,CHOOSE($B$4,'+cells.join(',')+'),"Unavailable")'];
    });
    model.getRange('C8:'+last+'10').format.font.color='#0000FF';
    if(!segmentRows.length)throw new Error('No eligible segments for selected currency');
    link(summary,'B14',"='ScenarioModel'!G"+totalRow);
    grid(model,14,['Segment','Base PD','Base LGD','Base EAD','Active PD','Active LGD','Active EAD','Research EL'],segmentRows.map(r=>{const a=scenario.assumptions.segment_assumptions[r.bucket];return[r.bucket,Number(a.pd),Number(a.lgd),Number(r.declared_ead.decimal_50),null,null,null,null];}),'SegmentModel');
    for(let row=15;row<15+segmentRows.length;row++){model.getRange(`E${row}:H${row}`).formulas=[[`=IF(AND(ISNUMBER(B${row}),ISNUMBER($B$8)),B${row}*$B$8/(1-B${row}+B${row}*$B$8),"Unavailable")`,`=IF(AND(ISNUMBER(C${row}),ISNUMBER($B$9)),MAX(0,MIN(1,C${row}+$B$9)),"Unavailable")`,`=IF(AND(ISNUMBER(D${row}),ISNUMBER($B$10)),D${row}*$B$10,"Unavailable")`,`=IF(COUNT(E${row}:G${row})=3,E${row}*F${row}*G${row},"Unavailable")`]];}
    model.getRange('B15:C'+bottom).setNumberFormat('0.00%');model.getRange('E15:F'+bottom).setNumberFormat('0.00%');model.getRange('D15:D'+bottom).setNumberFormat(money);model.getRange('G15:H'+bottom).setNumberFormat(money);model.getRange('B15:C'+bottom).format.font.color='#0000FF';model.getRange('D15:D'+bottom).format.font.color='#008000';model.getRange('F'+totalRow+':G'+totalRow).values=[['Total research EL',null]];model.getRange('G'+totalRow).formulas=[[`=IF(COUNT(H15:H${14+segmentRows.length})=${segmentRows.length},SUM(H15:H${14+segmentRows.length}),"Unavailable")`]];model.getRange('G'+totalRow).setNumberFormat(money);model.getRange('A'+(totalRow+3)).values=[['Base EAD and PD/LGD are pinned scenario inputs. Change assumptions to test Excel only.']];
  }else{link(summary,'B14',"='ScenarioModel'!G20");model.getRange('G20').values=[['Unavailable']];model.getRange('A8').values=[['Missing: versioned PD/LGD/EAD assumptions for this import.']];}
  const snapshots=[];
  if(scenario)for(const s of scenario.scenarios){const row=s.aggregates.find(r=>r.dimension==='total');snapshots.push(['Factorized EL',s.id,currency,null,Number(row.research_el.decimal_50),scenario.scenario_id]);}
  if(ecl)for(const r of ecl.probability_weighted_aggregates.filter(r=>r.dimension==='total'))snapshots.push(['Weighted research ECL','Declared weighted scenarios',r.currency,null,Number(r.research_ecl.decimal_50),ecl.ecl_id]);
  if(tail)for(const r of tail.results)for(const t of r.tails){snapshots.push(['VaR',r.id,r.currency,Number(t.alpha),t.var,tail.tail_id]);snapshots.push(['ES',r.id,r.currency,Number(t.alpha),t.es,tail.tail_id]);}
  grid(results,5,['Measure','Case','Currency','Level','Saved value','Research version'],snapshots,'ResearchSnapshots');results.getRange('B5:B35').format.columnWidth=32;results.getRange('F5:F35').format.columnWidth=34;results.getRange('D6:D35').setNumberFormat('0.00%');results.getRange('E6:E35').setNumberFormat(money);titleNote(results,'Saved Python results. Refresh in CreditAtlas after changing assumptions.');results.freezePanes.freezeRows(5);
  if(review){grid(reviews,5,['Field','Value'],[['Review ID',review.id],['Revision',review.revision],['Status',review.status],['Owner',review.owner],['Expiry',review.expires_on],['Rationale',review.rationale]],'ReviewRecord');reviews.getRange('B5:B11').format.columnWidth=70;reviews.getRange('B11').format.wrapText=true;reviews.getRange('B11').format.rowHeight=105;reviews.getRange('A14').values=[['Analyst notes in this workbook']];reviews.getRange('B14').values=[['']];reviews.getRange('B14').format={fill:'#FFF1CC',wrapText:true,rowHeight:90};reviews.getRange('A16').values=[['Workbook notes do not update the app review record. Save reviewed revisions in CreditAtlas.']];}else reviews.getRange('A5').values=[['No saved portfolio review for this source.']];reviews.getRange('A5:A16').format.columnWidth=31;
  grid(audit,5,['Control','Source control','Excel total','Difference'],[['Records',total.records,null,null],['Reported amount',Number(total.reported_amount_major_exact),null,null]],'SourceChecks');audit.getRange('C6:C7').formulas=[[`=SUM('Inventory'!D6:D${5+groups.length})`],[`=SUM('Inventory'!E6:E${5+groups.length})`]];audit.getRange('D6:D7').formulas=[['=C6-B6'],['=ROUND(C7-B7,2)']];audit.getRange('B7:C7').setNumberFormat(money);audit.getRange('D7').setNumberFormat('0.00;(0.00);0.00');audit.getRange('D6').conditionalFormats.add('cellIs',{operator:'notEqual',formula:0,format:{fill:'#FFE3E3',font:{bold:true,color:'#9B1C1C'}}});audit.getRange('D7').conditionalFormats.addCustom('ABS(D7)>0.01',{fill:'#FFE3E3',font:{bold:true,color:'#9B1C1C'}});titleNote(audit,'Terminal checks. Other sheets do not depend on these cells.');audit.getRange('A5:A7').format.columnWidth=28;
  if(cases.length){
    const loss=model.getRange('G'+totalRow);
    const selector=model.getRange('B4');
    for(const [index,item] of cases.entries()){
      selector.values=[[index+1]];
      wb.recalculate();
      const expected=Number(item.aggregates.find(r=>r.dimension==='total').research_el.decimal_50);
      const value=loss.values[0][0];
      if(!Number.isFinite(value)||!Number.isFinite(expected)||Math.abs(value-expected)>0.01)
        throw new Error('Excel EL mismatch for '+item.id);
    }
    selector.values=[[active]];
    const pd=model.getRange('B15'), previous=pd.values[0][0];
    pd.values=[[null]];
    wb.recalculate();
    if(loss.values[0][0]!=='Unavailable')throw new Error('Missing PD became zero loss');
    pd.values=[[0]];
    wb.recalculate();
    if(model.getRange('H15').values[0][0]!==0)throw new Error('Real zero PD was not retained');
    pd.values=[[previous]];
  }
}
wb.recalculate();
const scan=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:50},maxChars:1500});
if(!scan.ndjson.includes('matched 0 entries'))throw new Error('Workbook formula error scan failed: '+scan.ndjson);
await fs.mkdir(path.dirname(outputPath),{recursive:true});
const inspected=await wb.inspect({kind:'sheet',include:'id,name',maxChars:2000});
await fs.writeFile(outputPath+'.qa.json',JSON.stringify({sheets:inspected.ndjson,formulaErrors:scan.ndjson,mode},null,2));
for(const s of wb.worksheets.items){const range=mode==='template'?(s.name==='InputPositions'?'A1:M9':'A1:H14'):s.name==='SourceScope'?'A1:B30':'A1:H25';const preview=await wb.render({sheetName:s.name,range,scale:1,format:'png'});await fs.writeFile(outputPath+'.'+s.name+'.png',new Uint8Array(await preview.arrayBuffer()));}
const output=await SpreadsheetFile.exportXlsx(wb);await output.save(outputPath);
console.log(JSON.stringify({status:'exported',mode,output:outputPath}));
