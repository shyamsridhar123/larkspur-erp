const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadHandlers() {
	const handlers = { refresh() {}, validate() {} };
	const upstreamRefresh = handlers.refresh;
	const upstreamValidate = handlers.validate;
	const translations = [];
	const messages = [];
	const frappe = {
		ui: {
			form: {
				on(doctype, additions) {
					assert.equal(doctype, "Sales Order");
					for (const [event, handler] of Object.entries(additions)) {
						const previous = handlers[event];
						handlers[event] = (frm) => {
							if (previous) previous(frm);
							return handler(frm);
						};
					}
				},
			},
		},
		throw(message) {
			messages.push(message);
			throw new Error(message);
		},
	};
	const script = fs.readFileSync(
		path.join(__dirname, "..", "larkspur", "public", "js", "sales_order.js"),
		"utf8"
	);
	vm.runInNewContext(script, {
		frappe,
		__(message) {
			translations.push(message);
			return `translated: ${message}`;
		},
	});
	assert.notEqual(handlers.refresh, upstreamRefresh);
	assert.notEqual(handlers.validate, upstreamValidate);
	return { handlers, translations, messages };
}

function form(source, isNew, docstatus = 0) {
	const required = new Map();
	return {
		doc: { docstatus, custom_order_source: source },
		is_new: () => isNew,
		required,
		toggle_reqd(field, value) {
			required.set(field, value);
		},
	};
}

test("desk_requires_a_real_channel_on_create_and_edit", () => {
	const { handlers, translations, messages } = loadHandlers();
	const invalid = [undefined, null, "", "Unsupported", "Not recorded"];
	const channels = ["Phone", "Email", "Field visit", "Walk-in"];
	for (const isNew of [true, false]) {
		for (const source of [...invalid, ...channels]) {
			const frm = form(source, isNew);
			handlers.refresh(frm);
			assert.equal(frm.required.get("custom_order_source"), true);
			assert.equal(
				frm.doc.custom_order_source,
				source,
				"opening must not change the source"
			);
			if (invalid.includes(source)) {
				assert.throws(() => handlers.validate(frm), /translated: .*order source/i);
				assert.match(messages.at(-1), /Phone.*Email.*Field visit.*Walk-in/);
			} else {
				assert.doesNotThrow(() => handlers.validate(frm));
			}
			assert.equal(frm.doc.custom_order_source, source);
		}
	}
	assert.ok(translations.length > 0, "validation must use a translated visible error");
});

test("submitted_and_cancelled_orders_keep_their_edit_restrictions", () => {
	const { handlers } = loadHandlers();
	for (const docstatus of [1, 2]) {
		for (const source of [undefined, "", "Not recorded", "Phone"]) {
			const frm = form(source, false, docstatus);
			handlers.refresh(frm);
			assert.equal(frm.required.get("custom_order_source"), false);
			assert.doesNotThrow(() => handlers.validate(frm));
			assert.equal(frm.doc.custom_order_source, source);
		}
	}
});
