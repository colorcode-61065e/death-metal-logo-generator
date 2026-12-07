import type { ReactNode } from 'react'
import './pageFrame.css'

/** The frame of the page: a heading, a lead, an optional notice, and the page's sections. */
export function PageFrame({ className, title, lead, notice, children }: {
  className: string, title: ReactNode, lead: ReactNode, notice?: ReactNode, children: ReactNode,
}) {
  return <main className={'site-page ' + className}>
    <header className="site-page-header">
      <h1>{title}</h1>
      <p className="site-page-lead">{lead}</p>
      {notice !== undefined && <p className="site-page-notice">{notice}</p>}
    </header>
    {children}
  </main>
}
