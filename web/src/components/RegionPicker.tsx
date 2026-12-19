import { useEffect, useRef, useState } from "react"

interface ProvinceItem {
  name: string
  cities?: string[]
}

const CHINA_REGIONS: ProvinceItem[] = [
  { name: "浙江", cities: ["杭州", "宁波", "温州", "嘉兴", "湖州", "绍兴", "金华", "衢州", "舟山", "台州", "丽水"] },
  { name: "北京" },
  { name: "上海" },
  { name: "天津" },
  { name: "重庆" },
  { name: "江苏", cities: ["南京", "无锡", "徐州", "常州", "苏州", "南通", "连云港", "淮安", "盐城", "扬州", "镇江", "泰州", "宿迁"] },
  { name: "广东", cities: ["广州", "深圳", "珠海", "汕头", "佛山", "韶关", "湛江", "肇庆", "江门", "茂名", "惠州", "梅州", "汕尾", "河源", "阳江", "清远", "东莞", "中山", "潮州", "揭阳", "云浮"] },
  { name: "山东", cities: ["济南", "青岛", "淄博", "枣庄", "东营", "烟台", "潍坊", "济宁", "泰安", "威海", "日照", "临沂", "德州", "聊城", "滨州", "菏泽"] },
  { name: "福建", cities: ["福州", "厦门", "莆田", "三明", "泉州", "漳州", "南平", "龙岩", "宁德"] },
  { name: "安徽", cities: ["合肥", "芜湖", "蚌埠", "淮南", "马鞍山", "淮北", "铜陵", "安庆", "黄山", "滁州", "阜阳", "宿州", "六安", "亳州", "池州", "宣城"] },
  { name: "湖北", cities: ["武汉", "黄石", "十堰", "宜昌", "襄阳", "鄂州", "荆门", "孝感", "荆州", "黄冈", "咸宁", "随州", "恩施"] },
  { name: "湖南", cities: ["长沙", "株洲", "湘潭", "衡阳", "邵阳", "岳阳", "常德", "张家界", "益阳", "郴州", "永州", "怀化", "娄底", "湘西"] },
  { name: "河南", cities: ["郑州", "开封", "洛阳", "平顶山", "安阳", "鹤壁", "新乡", "焦作", "濮阳", "许昌", "漯河", "三门峡", "南阳", "商丘", "信阳", "周口", "驻马店"] },
  { name: "河北", cities: ["石家庄", "唐山", "秦皇岛", "邯郸", "邢台", "保定", "张家口", "承德", "沧州", "廊坊", "衡水"] },
  { name: "四川", cities: ["成都", "自贡", "攀枝花", "泸州", "德阳", "绵阳", "广元", "遂宁", "内江", "乐山", "南充", "眉山", "宜宾", "广安", "达州", "雅安", "巴中", "资阳"] },
  { name: "江西", cities: ["南昌", "景德镇", "萍乡", "九江", "新余", "鹰潭", "赣州", "吉安", "宜春", "抚州", "上饶"] },
  { name: "陕西", cities: ["西安", "铜川", "宝鸡", "咸阳", "渭南", "延安", "汉中", "榆林", "安康", "商洛"] },
  { name: "山西", cities: ["太原", "大同", "阳泉", "长治", "晋城", "朔州", "晋中", "运城", "忻州", "临汾", "吕梁"] },
  { name: "辽宁", cities: ["沈阳", "大连", "鞍山", "抚顺", "本溪", "丹东", "锦州", "营口", "阜新", "辽阳", "盘锦", "铁岭", "朝阳", "葫芦岛"] },
  { name: "吉林", cities: ["长春", "吉林", "四平", "辽源", "通化", "白山", "松原", "白城", "延边"] },
  { name: "黑龙江", cities: ["哈尔滨", "齐齐哈尔", "鸡西", "鹤岗", "双鸭山", "大庆", "伊春", "佳木斯", "七台河", "牡丹江", "黑河", "绥化"] },
  { name: "广西", cities: ["南宁", "柳州", "桂林", "梧州", "北海", "防城港", "钦州", "贵港", "玉林", "百色", "贺州", "河池", "来宾", "崇左"] },
  { name: "云南", cities: ["昆明", "曲靖", "玉溪", "保山", "昭通", "丽江", "普洱", "临沧", "大理", "红河", "楚雄"] },
  { name: "贵州", cities: ["贵阳", "六盘水", "遵义", "安顺", "毕节", "铜仁", "黔西南", "黔东南", "黔南"] },
  { name: "内蒙古", cities: ["呼和浩特", "包头", "乌海", "赤峰", "通辽", "鄂尔多斯", "呼伦贝尔", "巴彦淖尔", "乌兰察布"] },
  { name: "甘肃", cities: ["兰州", "嘉峪关", "金昌", "白银", "天水", "武威", "张掖", "平凉", "酒泉", "庆阳", "定西", "陇南"] },
  { name: "海南", cities: ["海口", "三亚", "三沙", "儋州"] },
  { name: "新疆", cities: ["乌鲁木齐", "克拉玛依", "吐鲁番", "哈密", "昌吉", "伊犁", "喀什", "阿克苏", "巴州"] },
  { name: "宁夏", cities: ["银川", "石嘴山", "吴忠", "固原", "中卫"] },
  { name: "青海", cities: ["西宁", "海东", "海西", "海南", "海北"] },
  { name: "西藏", cities: ["拉萨", "日喀则", "昌都", "林芝", "山南", "那曲", "阿里"] },
  { name: "香港" },
  { name: "澳门" },
  { name: "台湾" },
]

interface Props {
  value: string
  onChange: (next: string) => void
  placeholder?: string
  ariaLabel?: string
}

export function RegionPicker({
  value,
  onChange,
  placeholder = "选择或输入省市",
  ariaLabel = "地区",
}: Props) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [activeProv, setActiveProv] = useState<string>(() => {
    const found = CHINA_REGIONS.find((p) => value.startsWith(p.name))
    return found ? found.name : CHINA_REGIONS[0].name
  })

  useEffect(() => {
    if (!open) return
    const found = CHINA_REGIONS.find((p) => value.startsWith(p.name))
    if (found) setActiveProv(found.name)
  }, [open, value])

  useEffect(() => {
    if (!open) return
    function onDown(e: MouseEvent) {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false)
    }
    document.addEventListener("mousedown", onDown)
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("mousedown", onDown)
      document.removeEventListener("keydown", onKey)
    }
  }, [open])

  const current = CHINA_REGIONS.find((p) => p.name === activeProv) ?? CHINA_REGIONS[0]

  function pickProvince(prov: ProvinceItem) {
    setActiveProv(prov.name)
    if (!prov.cities || prov.cities.length === 0) {
      onChange(prov.name)
      setOpen(false)
    }
  }

  function pickCity(provName: string, city?: string) {
    onChange(city ? `${provName}${city}` : provName)
    setOpen(false)
  }

  return (
    <div className="regionPicker" ref={wrapRef}>
      <div className="regionInputWrap">
        <input
          aria-label={ariaLabel}
          value={value}
          placeholder={placeholder}
          onFocus={() => setOpen(true)}
          onChange={(e) => onChange(e.target.value)}
        />
        {value && (
          <button
            type="button"
            className="regionClearBtn"
            aria-label="清空地区"
            title="清空"
            onClick={() => onChange("")}
          >
            ×
          </button>
        )}
        <button
          type="button"
          className="regionDropBtn"
          aria-label="选择省市"
          aria-expanded={open}
          onClick={() => setOpen((prev) => !prev)}
        >
          ▾
        </button>
      </div>
      {open && (
        <div className="regionPopover" role="dialog" aria-label="选择省市">
          <div className="regionProvCol" role="listbox" aria-label="省份">
            {CHINA_REGIONS.map((prov) => (
              <button
                key={prov.name}
                type="button"
                className={`regionOpt${activeProv === prov.name ? " is-active" : ""}`}
                onClick={() => pickProvince(prov)}
              >
                {prov.name}
              </button>
            ))}
          </div>
          <div className="regionCityCol" role="listbox" aria-label="城市">
            <button
              type="button"
              className={`regionOpt regionAllOpt${value === current.name ? " is-active" : ""}`}
              onClick={() => pickCity(current.name)}
            >
              {current.cities ? `${current.name}（全省）` : current.name}
            </button>
            {(current.cities ?? []).map((city) => {
              const full = `${current.name}${city}`
              return (
                <button
                  key={city}
                  type="button"
                  className={`regionOpt${value === full ? " is-active" : ""}`}
                  onClick={() => pickCity(current.name, city)}
                >
                  {city}
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
