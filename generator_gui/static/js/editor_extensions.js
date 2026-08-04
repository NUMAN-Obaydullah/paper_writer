import Mention from '@tiptap/extension-mention';
import { Node, mergeAttributes, InputRule } from '@tiptap/core';
import katex from 'katex';

// ---------------------------------------------------------
// 1. The Citation Tagging System
// ---------------------------------------------------------
export const CitationExtension = Mention.extend({
  name: 'citation',
  
  // Change the trigger to match academic workflows (e.g., typing "@" or "[@")
  addOptions() {
    return {
      ...this.parent?.(),
      HTMLAttributes: { class: 'citation-tag bg-blue-100 text-blue-800 rounded px-1 text-sm' },
      suggestion: {
        char: '@', 
        pluginKey: 'citationKey',
      },
    }
  },

  // Render the citation as [Author et al. 2023] instead of @Name
  renderHTML({ node, HTMLAttributes }) {
    return [
      'span',
      mergeAttributes(this.options.HTMLAttributes, { 'data-cite-key': node.attrs.id }),
      `[${node.attrs.label}]`, // Displays as [Vaswani 2017]
    ]
  },

  // Plain-text serialisation must emit the cite key, not the human label.
  // node.attrs.id is the BibTeX key from /api/projects/<id>/citations/, and
  // [@key] is the marker services/citations.py resolves into \cite{...} at
  // export. Serialising the label instead would produce a citation that looks
  // right in the editor and resolves to nothing in the PDF.
  renderText({ node }) {
    return `[@${node.attrs.id}]`
  },
});

// ---------------------------------------------------------
// 2. The LaTeX Math Extension (KaTeX)
// ---------------------------------------------------------
// Regex to catch inline math: $E=mc^2$
const INLINE_MATH_REGEX = /\$([^$]+)\$/;
// Regex to catch block math: $$E=mc^2$$
const BLOCK_MATH_REGEX = /\$\$([^$]+)\$\$/;

export const MathExtension = Node.create({
  name: 'math',
  group: 'inline',
  inline: true,
  selectable: true,
  atom: true, // Prevents the user from partially deleting the math node

  addAttributes() {
    return {
      latex: { default: '' },
      isBlock: { default: false }
    }
  },

  parseHTML() {
    return [{ tag: 'span[data-latex]' }]
  },

  renderHTML({ HTMLAttributes }) {
    return ['span', mergeAttributes(HTMLAttributes, { 'data-latex': HTMLAttributes.latex })]
  },

  // This is where the live rendering happens
  addNodeView() {
    return ({ node }) => {
      const dom = document.createElement('span');
      dom.classList.add(node.attrs.isBlock ? 'math-block' : 'math-inline');
      
      try {
        katex.render(node.attrs.latex, dom, {
          displayMode: node.attrs.isBlock,
          throwOnError: false, // Prevents crashing the editor on syntax errors
          errorColor: '#cc0000',
        });
      } catch (err) {
        dom.textContent = node.attrs.latex;
      }
      
      return { dom }
    }
  },

  // This converts the raw text into the Math Node as it streams in
  addInputRules() {
    return [
      new InputRule({
        find: INLINE_MATH_REGEX,
        handler: ({ state, range, match }) => {
          const { tr } = state;
          const start = range.from;
          const end = range.to;
          
          tr.replaceWith(start, end, this.type.create({ 
            latex: match[1], 
            isBlock: false 
          }));
        },
      }),
      new InputRule({
        find: BLOCK_MATH_REGEX,
        handler: ({ state, range, match }) => {
          const { tr } = state;
          tr.replaceWith(range.from, range.to, this.type.create({ 
            latex: match[1], 
            isBlock: true 
          }));
        },
      }),
    ]
  },
});
