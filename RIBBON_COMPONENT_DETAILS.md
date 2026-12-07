# Implementation Details - Ribbon-Style UI Components

## Supporting Evidence Component Structure

### New DOM Structure
```tsx
<section aria-label="Supporting evidence inputs">
  <h3>Supporting evidence</h3>
  <p>Upload documents or fetch Jira stories...</p>
  
  {/* Ribbon Container */}
  <div className="space-y-3 rounded-lg border bg-secondary/30 p-4">
    
    {/* Row 1: Design Documents */}
    <div className="flex flex-wrap items-center gap-3 border-b pb-3">
      <div className="flex items-center gap-2 min-w-fit">
        <FileText className="h-4 w-4" />
        <span className="text-sm font-medium">Design documents</span>
      </div>
      <FileUpload ribbonMode ... />
      <span className="text-xs">DOCX, PDF, TXT, MD</span>
    </div>
    
    {/* Row 2: Existing Requirements */}
    <div className="flex flex-wrap items-center gap-3 border-b pb-3">
      <div className="flex items-center gap-2 min-w-fit">
        <Sheet className="h-4 w-4" />
        <span className="text-sm font-medium">Existing requirements</span>
      </div>
      <FileUpload ribbonMode ... />
      <span className="text-xs">XLSX, XLS, TXT, MD</span>
    </div>
    
    {/* Row 3: Jira Stories with Toggle */}
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2 min-w-fit">
          <Files className="h-4 w-4" />
          <span className="text-sm font-medium">Jira stories</span>
        </div>
        
        {/* Jira Source Toggle */}
        <div role="radiogroup" className="flex gap-2">
          <label>
            <input type="radio" value="files" ... />
            <span>Local</span>
          </label>
          <label>
            <input type="radio" value="jira" ... />
            <span>Jira</span>
          </label>
        </div>
        
        {/* Conditional: Show if Local selected */}
        {source === 'files' && (
          <>
            <FileUpload ribbonMode ... />
            <span className="text-xs">JSON, TXT, MD</span>
          </>
        )}
        
        {/* Conditional: Show if Jira selected */}
        {source === 'jira' && (
          <Button onClick={() => setJiraOpen(true)}>
            Fetch stories
          </Button>
        )}
      </div>
      
      {/* Jira Status */}
      {source === 'jira' && (
        <p className="text-xs text-muted-foreground pl-6">
          {connected ? 'Jira connected...' : 'Connect your Jira...'}
        </p>
      )}
    </div>
  </div>
  
  {/* Jira Dialog - remains unchanged */}
  <Dialog open={jiraOpen} ...>...</Dialog>
  
  {/* Status Messages - inline below section */}
  {failure && <p role="alert">{failure}</p>}
  {message && <p role="status">{message}</p>}
</section>
```

### CSS Classes Reference

**Container styling:**
```css
/* Ribbon main container */
.space-y-3.rounded-lg.border.bg-secondary/30.p-4
  - space-y-3: gap between rows
  - rounded-lg: border-radius
  - border: solid border
  - bg-secondary/30: subtle gray background (30% opacity)
  - p-4: 1rem padding

/* Row separator */
.border-b.pb-3.last:border-b-0
  - border-b: bottom border
  - pb-3: padding below
  - last:border-b-0: remove border from last row

/* Row content */
.flex.flex-wrap.items-center.gap-3
  - flex: flexbox layout
  - flex-wrap: wrap to next line
  - items-center: vertical center alignment
  - gap-3: space between items

/* Icon label group */
.flex.items-center.gap-2.min-w-fit
  - flex: flexbox
  - items-center: vertical center
  - gap-2: space between icon and text
  - min-w-fit: prevent shrinking
```

---

## Source Code Component Structure

### New DOM Structure
```tsx
{/* Hidden when not step 1 */}
<div hidden={step !== 1}>
  <div className="grid items-start gap-6 lg:grid-cols-2">
    
    {/* Source Code Section */}
    <section aria-label="Source code inputs">
      <h3>Source code</h3>
      <p>Upload code or choose repository...</p>
      
      {/* Ribbon Container */}
      <div className="space-y-3 rounded-lg border bg-secondary/30 p-4">
        
        {/* Row 1: Source Selection & Upload Type Toggle */}
        <div className="flex flex-wrap items-center gap-3 border-b pb-3">
          <Label className="text-sm font-medium">Source</Label>
          <Select id="code-source" value={codeSource} ...>
            <option value="uploads">Upload code</option>
            <option value="repository">Git repository</option>
          </Select>
        </div>
        
        {/* Conditional: Uploads Mode */}
        {codeSource === 'uploads' && (
          <div className="space-y-3">
            {/* Upload Type Toggle Buttons */}
            <div className="flex flex-wrap items-center gap-2" role="group">
              <Button
                type="button"
                variant="outline"
                size="sm"
                className={options.upload_kind === 'LOCAL_FILES' 
                  ? 'border-primary bg-primary text-primary-foreground'
                  : ''}
              >
                📄 Files
              </Button>
              <Button ...>📁 Folder</Button>
              <Button ...>📦 ZIP</Button>
            </div>
            
            {/* File Upload in Ribbon Mode */}
            <div className="flex flex-wrap items-center gap-3">
              <FileUpload ribbonMode ... />
              <span className="text-xs">Files</span>
            </div>
            
            {/* Archive Limits (conditional) */}
            {options.upload_kind === 'ARCHIVE' && (
              <div className="text-xs text-muted-foreground ml-6 pl-3 border-l">
                <p>Max 100,000 files</p>
                <p>Max 10,000 entries per ZIP</p>
              </div>
            )}
          </div>
        )}
        
        {/* Conditional: Repository Mode */}
        {codeSource === 'repository' && (
          <div className="space-y-3 ml-6 pl-3 border-l">
            <div className="space-y-2">
              <Label className="text-xs font-medium">Repository URL</Label>
              <Input 
                type="url"
                placeholder="https://github.com/owner/repo.git"
                value={options.repo_url ?? ''}
                className="h-7 text-xs"
              />
            </div>
            
            {/* Branch and Path in 2-column grid */}
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <Label className="text-xs font-medium">Branch (optional)</Label>
                <Input ... className="h-7 text-xs" />
              </div>
              <div className="space-y-1">
                <Label className="text-xs font-medium">Path (optional)</Label>
                <Input ... className="h-7 text-xs" />
              </div>
            </div>
          </div>
        )}
        
        {/* Conditional: Local Directory Mode */}
        {codeSource === 'local' && (
          <div className="space-y-2 ml-6 pl-3 border-l">
            <Label className="text-xs font-medium">Server directory path</Label>
            <Input ... className="h-7 text-xs" />
          </div>
        )}
      </div>
    </section>
    
    {/* Supporting Evidence Section (alongside) */}
    <SupportingEvidence ... />
  </div>
</div>
```

### CSS Classes for Nesting
```css
/* Nested content with left border */
.space-y-3.ml-6.pl-3.border-l
  - ml-6: left margin for indent (1.5rem)
  - pl-3: left padding
  - border-l: left border line
  - space-y-3: gap between items within

/* Grid for repository fields */
.grid.grid-cols-2.gap-2
  - grid: CSS Grid layout
  - grid-cols-2: 2 columns
  - gap-2: space between columns
```

---

## FileUpload Component - Ribbon Mode

### Ribbon Mode Rendering
```tsx
if (ribbonMode) {
  return (
    <div className="flex items-center gap-2">
      {/* Hidden file input */}
      <input
        ref={input}
        type="file"
        multiple
        accept={accept}
        className="hidden"
        onChange={(event) => {
          onChange(Array.from(event.target.files ?? []))
          event.target.value = ''
        }}
      />
      
      {/* Upload Button */}
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="h-7 gap-1.5 px-2"
        onClick={() => input.current?.click()}
      >
        <Upload className="h-3 w-3" />
        <span className="text-xs">{action}</span>
      </Button>
      
      {/* File Status Badge (shown only if files selected) */}
      {files.length > 0 && (
        <div className="inline-flex items-center gap-1">
          <FileCheck2 className="h-3 w-3 text-green-600" />
          <span className="text-xs text-green-600 font-medium">
            {files.length} file{files.length !== 1 ? 's' : ''}
          </span>
          <button
            type="button"
            className="ml-1 hover:text-destructive"
            onClick={() => onChange([])}
          >
            <X className="h-3 w-3" />
          </button>
        </div>
      )}
    </div>
  )
}
```

### Standard Mode Rendering
```tsx
// When ribbonMode is false (default)
return (
  <section className="rounded-lg border border-dashed bg-background p-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-3">
        {/* Icon and title */}
      </div>
      <Button ...>
        <Upload className="mr-2 h-4 w-4" />
        {action}
      </Button>
    </div>
    
    {/* Full file list when files selected */}
    {files.length > 0 && (
      <div className="mt-3 space-y-2">
        {/* Large file count badge */}
        {/* Full file listing */}
      </div>
    )}
  </section>
)
```

---

## Styling Patterns

### Compact Button Styling
```tsx
<Button
  size="sm"           // height: 2.25rem
  className="h-7      // override to 1.75rem
            gap-1.5   // spacing between icon and text
            px-2      // minimal horizontal padding
            text-xs"  // small font
/>
```

**Result:** Height 28px, tight padding, tiny text - fits inline

### Ribbon Row Pattern
```tsx
<div className="flex flex-wrap items-center gap-3 border-b pb-3 last:border-b-0">
  {/* Item 1 */}
  {/* Item 2 */}
  {/* Item 3 */}
</div>
```

**Features:**
- Horizontal layout with wrap support
- Vertical center alignment
- 12px gap between items
- Border separator below (except last row)
- 12px bottom padding

### Conditional Nesting
```tsx
{conditionalMode && (
  <div className="ml-6 pl-3 border-l space-y-3">
    {/* Indented content group */}
  </div>
)}
```

**Visual effect:**
- 24px left margin
- 12px left padding
- Left border line
- Grouped spacing

---

## Responsive Breakpoints

### Large Screens (lg: 1024px+)
- Source and Supporting Evidence in 2-column grid
- Controls stay on single line
- Full width for text inputs

### Medium Screens (md: 768px+)
- Stack vertically
- Buttons wrap to next line if needed
- 2-column grid for input fields

### Small Screens (sm: 640px+)
- Full-width stacked
- Buttons wrap aggressively
- Input fields stack vertically

---

## Color Palette

**Standard state:**
```css
border: var(--input)              /* Light gray border */
background: bg-secondary/30       /* 30% opacity secondary */
```

**Active/Selected state:**
```css
border: var(--primary)            /* Primary color */
background: var(--primary)        /* Solid primary */
color: var(--primary-foreground)  /* Contrasting text */
```

**Status colors:**
```css
text-green-600       /* Success indicators */
text-destructive     /* Error messages */
text-muted-foreground /* Disabled/hint text */
```

---

## Accessibility Attributes

### Labels
```tsx
<label>
  <input type="radio" ... />
  <span>Option text</span>
</label>
```

### Groups
```tsx
<div role="radiogroup" aria-label="Upload type">
  {/* Radio button options */}
</div>
```

### Status Messages
```tsx
<p role="status">{message}</p>   {/* For announcements */}
<p role="alert">{error}</p>      {/* For errors */}
```

### Dialog
```tsx
<Dialog open={open} onOpenChange={setOpen}>
  <DialogContent>
    <DialogHeader>
      <DialogTitle>Title</DialogTitle>
      <DialogDescription>Help text</DialogDescription>
    </DialogHeader>
  </DialogContent>
</Dialog>
```

---

## Browser DevTools CSS Inspection

To inspect ribbon components:

1. **Supporting Evidence container:**
   ```css
   div.space-y-3.rounded-lg.border.bg-secondary/30.p-4
   ```

2. **Source Code container:**
   ```css
   div.space-y-3.rounded-lg.border.bg-secondary/30.p-4
   ```

3. **Ribbon mode file upload:**
   ```css
   div.flex.items-center.gap-2  /* wrapper */
   button.h-7.gap-1.5.px-2      /* upload button */
   span.text-xs.text-green-600  /* file badge */
   ```

---

## Testing Selectors

For automated testing (e.g., Cypress, Playwright):

```javascript
// Supporting evidence section
cy.get('[aria-label="Supporting evidence inputs"]')

// Design documents upload
cy.get('#design-files')
cy.contains('Design documents')

// Jira source toggle
cy.get('[role="radiogroup"][aria-label="Jira story source"]')

// Fetch stories button
cy.contains('Fetch stories').click()

// Source code section
cy.get('[aria-label="Source code inputs"]')

// Upload type toggle
cy.get('[role="group"][aria-label="Upload type"]')

// Repository URL input
cy.get('#repo-url')

// Upload button in ribbon mode
cy.get('#code-files').parent().find('button').contains('Upload')
```

---

## Performance Considerations

- **No new dependencies:** Uses existing UI components
- **CSS-based:** No JavaScript runtime overhead
- **Flexbox:** Native browser layout (highly optimized)
- **Bundle size:** No increase (~0 KB additional)
- **Render performance:** Identical to previous version
- **Paint/composite:** Minimal due to simple DOM structure

---

## Migration Notes for Developers

If extending this pattern to other sections:

1. **Copy the ribbon container structure:**
   ```tsx
   <div className="space-y-3 rounded-lg border bg-secondary/30 p-4">
   ```

2. **Use border-b for row separators:**
   ```tsx
   className="border-b pb-3 last:border-b-0"
   ```

3. **Use ml-6 pl-3 border-l for nested content:**
   ```tsx
   className="ml-6 pl-3 border-l"
   ```

4. **Apply ribbonMode to FileUpload:**
   ```tsx
   <FileUpload ribbonMode ... />
   ```

5. **Keep text sizes consistent:**
   - Labels: `text-sm font-medium`
   - Helper text: `text-xs text-muted-foreground`
   - Buttons: `size="sm"` with `text-xs`

This pattern provides a consistent, professional UI that feels familiar to users of modern desktop applications.
