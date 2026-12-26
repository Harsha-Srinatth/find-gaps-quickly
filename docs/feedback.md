# Would this help you before you write code?

I am building a tool that reads a Python project and shows where an AI feature could fit, what it would change and some of what could break. It does this before anyone writes code.

Below is one real result, then five questions. The tool is free, but its AI steps use your own Claude plan or your own API key. Reading takes about 5 minutes, and you do not need to know the example project. **Critical answers help me most.** If you would never use this, please tell me why.

## The example

The project is [InvenTree](https://github.com/inventree/InvenTree), an open-source system to manage parts and stock. I asked the tool one thing: "Where could AI be useful in this product?" This is the first of its three ideas. I left some items out to keep it short, but the sentences are from the tool.

> **What is checked, and what is a guess:** the code locations, and the arrows between existing files, were checked in the code. Everything else is a proposal by an AI (Claude Opus 5.6). So each place exists, but the sentence about it can still be wrong. Nobody who knows InvenTree has judged this idea.

### Read supplier quotes into purchase order lines

A buyer picks a PDF quote or order confirmation that is attached to a purchase order. The AI reads the item table and prepares draft order lines, which the buyer checks on the existing import screens before anything is saved.

**Why it fits:** Suppliers often send quotes and confirmations as PDF files, and every supplier uses a different layout. The importer only accepts table files such as CSV and Excel, so a buyer must retype a PDF.

**What shows this in the code:**

- [`load_data_file`](https://github.com/inventree/InvenTree/blob/6c5cb2910a0a2dc9955a45b2e6064e23e3fe408f/src/backend/InvenTree/importer/operations.py#L14): The importer rejects any file that is not in the list of supported table formats, so a PDF cannot be imported today.
- [`PurchaseOrderLineItemSerializer`](https://github.com/inventree/InvenTree/blob/6c5cb2910a0a2dc9955a45b2e6064e23e3fe408f/src/backend/InvenTree/order/serializers.py#L578): Purchase order lines are already an import target, with supplier part, quantity, price, currency and target date.
- [`Attachment`](https://github.com/inventree/InvenTree/blob/6c5cb2910a0a2dc9955a45b2e6064e23e3fe408f/src/backend/InvenTree/common/models.py#L2035): Files can be stored against a record such as an order, with a link back to that record.

**Without AI:** Ask the supplier for a CSV or Excel file and use the current importer. This is good enough when most orders go to a few suppliers who can send such files, or when orders have only a few lines.

#### Before

```mermaid
flowchart LR
  f2["InvenTree/api_version.py"]
  f3["common/models.py"]
  f4["setting/system.py"]
  f5["common/settings.py"]
  f6["importer/models.py"]
  f7["order/api.py"]
  f3 --> f5
  f3 --> f4
  f4 --> f3
  f5 --> f3
  f5 --> f4
  f6 --> f3
  f7 --> f3
  f7 --> f5
```

#### After

```mermaid
flowchart LR
  f1["InvenTree/ai.py"]
  f2["InvenTree/api_version.py"]
  f3["common/models.py"]
  f4["setting/system.py"]
  f5["common/settings.py"]
  f6["importer/models.py"]
  f7["order/api.py"]
  f8["order/document_import.py"]
  f3 --> f5
  f3 --> f4
  f4 --> f3
  f5 --> f3
  f5 --> f4
  f6 --> f3
  f7 --> f3
  f7 --> f5
  f1 ==> f5
  f7 ==> f8
  f8 ==> f1
  f8 ==> f3
  f8 ==> f6
  classDef changed fill:#fff3bf,stroke:#e67700,color:#000
  classDef new fill:#d3f9d8,stroke:#2b8a3e,color:#000
  class f2 changed
  class f4 changed
  class f7 changed
  class f1 new
  class f8 new
```

An arrow means "imports". Yellow files change and green files are new. Thick arrows are proposed.

#### Files to change

- [`order/api.py`](https://github.com/inventree/InvenTree/blob/6c5cb2910a0a2dc9955a45b2e6064e23e3fe408f/src/backend/InvenTree/order/api.py#L389): Add a POST action beside receive that takes an attachment ID. It checks that the attachment belongs to this order and that the user may change order lines, calls the new reader, and returns the ID of the new import session.
- [`common/setting/system.py`](https://github.com/inventree/InvenTree/blob/6c5cb2910a0a2dc9955a45b2e6064e23e3fe408f/src/backend/InvenTree/common/setting/system.py#L161): Add a protected setting for the AI service key and a setting for the model name. The feature stays off while the key is empty.
- [`InvenTree/api_version.py`](https://github.com/inventree/InvenTree/blob/6c5cb2910a0a2dc9955a45b2e6064e23e3fe408f/src/backend/InvenTree/InvenTree/api_version.py#L4): Raise the API version and add a note about the new action, as the project does for other API changes.

#### New files

- `InvenTree/ai.py`: One small function that sends text or a PDF to the chosen AI service with a time limit, and returns data in a fixed structure.
- `order/document_import.py`: Asks the AI for the item rows and writes them as a CSV file whose headers match the order line field names.

#### What could break

6 other files and 3 test files import a file that changes. The full result lists them.

- The AI may misread a quantity or price, or mix up unit price and line total. A row can pass validation and still be wrong, so the buyer needs the PDF visible while checking. ([`validate`](https://github.com/inventree/InvenTree/blob/6c5cb2910a0a2dc9955a45b2e6064e23e3fe408f/src/backend/InvenTree/order/serializers.py#L800))
- Automatic lookup also tries the database ID. A SKU made only of digits could match the wrong supplier part, so the lookup field must be set to SKU. ([`lookup_related_field`](https://github.com/inventree/InvenTree/blob/6c5cb2910a0a2dc9955a45b2e6064e23e3fe408f/src/backend/InvenTree/importer/models.py#L903))
- If the order already has lines, importing a confirmation could add the same items twice. ([`PurchaseOrder`](https://github.com/inventree/InvenTree/blob/6c5cb2910a0a2dc9955a45b2e6064e23e3fe408f/src/backend/InvenTree/order/models.py#L679))

#### Questions to answer first

- May supplier prices and documents be sent to an outside AI service, or must the model run on the company's own server?
- How many of your suppliers send only PDF files, and can you collect about 20 real examples to measure how often the rows are right?
- Would you rather ship this as an optional plugin than as part of the core product?

## Five questions

Short answers are fine. Please start with your role and the rough size of the codebase you work on.

1. Think of the last time you added a feature to code you did not know well. How did you find out what to change, and what was the hardest part?
2. Which part of the example, if any, would help you? Which part would you skip?
3. What is wrong, unclear or missing in it?
4. Compared with how you do this today, would this document be better, about the same or worse? Why?
5. The tool sends Python code from the project to Anthropic, the company behind the AI. Would you run it on your own project? Why, or why not?

**How to answer:** reply to the person who sent you this link. Please do not send private code, or anything about your company that is not public.

---

This is an independent project. InvenTree did not ask for this example and is not connected to it. InvenTree is published under the MIT licence.
