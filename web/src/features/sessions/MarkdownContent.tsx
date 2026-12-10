import type { ComponentProps } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

export function MarkdownContent({ content }: { content: string }) {
  return (
    <div className="markdown-content">
      <Markdown
        remarkPlugins={[remarkGfm]}
        skipHtml
        disallowedElements={['img']}
        components={{
          a: MarkdownLink,
          table: MarkdownTable,
        }}
      >
        {content}
      </Markdown>
    </div>
  )
}

function MarkdownLink({
  node: _node,
  ...props
}: ComponentProps<'a'> & { node?: unknown }) {
  const external = Boolean(
    props.href && /^https?:\/\//i.test(props.href),
  )
  return (
    <a
      {...props}
      target={external ? '_blank' : undefined}
      rel={external ? 'noreferrer noopener' : undefined}
    />
  )
}

function MarkdownTable({
  node: _node,
  ...props
}: ComponentProps<'table'> & { node?: unknown }) {
  return (
    <div className="markdown-table-scroll">
      <table {...props} />
    </div>
  )
}
