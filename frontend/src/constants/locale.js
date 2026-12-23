const DAYS = ['日', '一', '二', '三', '四', '五', '六']
const MONTHS = Array.from({ length: 12 }, (_, index) => `${index + 1} 月`)

// The texts of the PrimeVue components used here. The others stay in English.
export const PRIMEVUE_TEXTS = {
  accept: '確定',
  reject: '取消',
  emptyMessage: '沒有選項',
  emptyFilterMessage: '沒有符合的選項',
  emptySearchMessage: '沒有符合的選項',
  dayNames: DAYS.map((day) => `星期${day}`),
  dayNamesShort: DAYS.map((day) => `週${day}`),
  dayNamesMin: DAYS,
  monthNames: MONTHS,
  monthNamesShort: MONTHS,
  showMonthAfterYear: true,
  chooseYear: '選擇年份',
  chooseMonth: '選擇月份',
  chooseDate: '選擇日期',
  prevDecade: '前十年',
  nextDecade: '後十年',
  prevYear: '前一年',
  nextYear: '後一年',
  prevMonth: '上個月',
  nextMonth: '下個月',
  prevHour: '前一小時',
  nextHour: '後一小時',
  prevMinute: '前一分鐘',
  nextMinute: '後一分鐘',
  am: '上午',
  pm: '下午',
  today: '今天',
  clear: '清除',
}
