import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** Markdown from the model. Raw HTML is not rendered, and images are left out because
 *  loading one would tell its server something about the user. */
export function Answer({ text }: { text: string }) {
  return (
    <div className="prose-answer max-w-[70ch] leading-relaxed [overflow-wrap:anywhere]">
      <Markdown
        remarkPlugins={[remarkGfm]}
        disallowedElements={['img']}
        components={{
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noreferrer noopener">
              {children}
            </a>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  )
}
