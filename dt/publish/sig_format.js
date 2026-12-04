// The one definition of how a value is displayed: three significant figures. Display only; stored values are not rounded.
// Shared by the register, the lead view and the card (dt/publish/register_page.py sig_js()); the rounding notice the pages show is the product manager's
// 'Values notice, display rounding' row. A negative value keeps its sign, zero is '0', and a value of 1000 or more keeps its integer part (1234.5 -> 1230).
const sig=v=>v===0?"0":String(Number(v.toPrecision(3)));
