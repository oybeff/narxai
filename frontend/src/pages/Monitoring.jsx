import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get, fmt, pct } from '../api.js'
import { PageHead, Select, SourceLine, Status, useApi } from '../components/ui.jsx'

export default function Monitoring() {
  const products = useApi(() => get('/products'), [])
  const [pid, setPid] = useState('siat-017')
  const cmp = useApi(() => get('/regions/compare', { product_id: pid }), [pid])
  const unit = products.data?.find((p) => p.product_id === pid)?.unit_label

  return (
    <>
      <PageHead title="Цены по регионам">
        {products.data && (
          <Select
            label="Товар"
            value={pid}
            onChange={setPid}
            options={products.data.map((p) => ({ value: p.product_id, label: p.name_ru }))}
          />
        )}
      </PageHead>
      <Status state={cmp} empty={(d) => !d.regions.length}>
        {(d) => (
          <>
            <p className="mb-4 text-muted">
              {d.name}, {d.period}. Средняя по республике: <b className="text-ink">{fmt(d.national_price)} {unit}</b>
            </p>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-[15px]">
                <thead className="border-b border-line text-sm text-muted">
                  <tr>
                    <th className="py-2 font-medium">Регион</th>
                    <th className="py-2 text-right font-medium">Цена, {unit}</th>
                    <th className="py-2 text-right font-medium">К средней по стране</th>
                    <th className="py-2 text-right font-medium">За год</th>
                    <th className="py-2"></th>
                  </tr>
                </thead>
                <tbody>
                  {d.regions.map((r) => (
                    <tr key={r.region} className="border-b border-line/70">
                      <td className="py-2.5">{r.region}</td>
                      <td className="py-2.5 text-right font-medium">{fmt(r.price)}</td>
                      <td className={`py-2.5 text-right ${r.vs_national_pct > 10 ? 'font-semibold text-pomegranate' : ''}`}>
                        {pct(r.vs_national_pct)}
                      </td>
                      <td className="py-2.5 text-right">{pct(r.yoy_pct)}</td>
                      <td className="py-2.5 text-right">
                        <Link
                          className="text-sm text-cobalt underline underline-offset-4"
                          to={`/product?pid=${pid}&region=${encodeURIComponent(r.region)}`}
                        >
                          Почему такая цена
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <SourceLine source="SIAT, дехканские рынки" period={d.period} unit={unit} />
          </>
        )}
      </Status>
    </>
  )
}
