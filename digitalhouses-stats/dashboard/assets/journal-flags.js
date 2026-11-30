"use strict";
// DH Stats-only display adapter. Use structured journal parameters; do not
// infer countries from arbitrary log text or modify stored journal entries.
const statsJournalFlagCodes = new Set(["AD","AE","AF","AG","AI","AL","AM","AO","AQ","AR","AS","AT","AU","AW","AX","AZ","BA","BB","BD","BE","BF","BG","BH","BI","BJ","BL","BM","BN","BO","BQ","BR","BS","BT","BV","BW","BY","BZ","CA","CC","CD","CF","CG","CH","CI","CK","CL","CM","CN","CO","CP","CR","CU","CV","CW","CX","CY","CZ","DE","DG","DJ","DK","DM","DO","DZ","EC","EE","EG","EH","ER","ES","ET","EU","FI","FJ","FK","FM","FO","FR","GA","GB","GD","GE","GF","GG","GH","GI","GL","GM","GN","GP","GQ","GR","GS","GT","GU","GW","GY","HK","HM","HN","HR","HT","HU","IC","ID","IE","IL","IM","IN","IO","IQ","IR","IS","IT","JE","JM","JO","JP","KE","KG","KH","KI","KM","KN","KP","KR","KW","KY","KZ","LA","LB","LC","LI","LK","LR","LS","LT","LU","LV","LY","MA","MC","MD","ME","MF","MG","MH","MK","ML","MM","MN","MO","MP","MQ","MR","MS","MT","MU","MV","MW","MX","MY","MZ","NA","NC","NE","NF","NG","NI","NL","NO","NP","NR","NU","NZ","OM","PA","PC","PE","PF","PG","PH","PK","PL","PM","PN","PR","PS","PT","PW","PY","QA","RE","RO","RS","RU","RW","SA","SB","SC","SD","SE","SG","SH","SI","SJ","SK","SL","SM","SN","SO","SR","SS","ST","SV","SX","SY","SZ","TC","TD","TF","TG","TH","TJ","TK","TL","TM","TN","TO","TR","TT","TV","TW","TZ","UA","UG","UM","UN","US","UY","UZ","VA","VC","VE","VG","VI","VN","VU","WF","WS","XK","XX","YE","YT","ZA","ZM","ZW"]);
function renderStatsCountryFlag(target,row) {
  const code=String(row.params?.country||"").toUpperCase();
  const name=row.params?.country_name;
  if (!statsJournalFlagCodes.has(code) || ["XX","ZZ"].includes(code) || typeof name!=="string" || !name) return;
  const text=target.textContent;
  const label=name+" ("+code+")";
  const at=text.indexOf(label);
  if(at<0) return;
  let prefix=text.slice(0,at);
  // Older new-country messages already contain an emoji flag; replace it
  // rather than displaying two flags (Windows may render it as letters).
  const emoji=Array.from(code,c=>String.fromCodePoint(0x1F1E6+c.charCodeAt(0)-65)).join("");
  if(prefix.endsWith(emoji+" ")) prefix=prefix.slice(0,-(emoji.length+1));
  const flag=document.createElement("img");
  flag.className="stats-journal-flag";
  flag.src="./assets/flags/"+code.toLowerCase()+".svg";
  flag.alt="";
  flag.width=20;flag.height=15;
  target.replaceChildren(document.createTextNode(prefix),flag,document.createTextNode(" "+text.slice(at)));
}
